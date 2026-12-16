"""Exercise the standalone monitor in headless Chrome with an isolated profile and fake WebHID."""
import os
import sys
import hashlib
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
PAGE = (HERE / "esp32-rmk-dongle.html").read_text()
SETUP = """<script>
const hid=new EventTarget(), log=[];
let deviceColors=null,colorWrites=0;
let config=null, balanced=false,fixed=false,minutes=5,writes=0;
let response='active',clock=10000,openCount=0,badQuery=false,hidden=false;
Object.defineProperty(document,'hidden',{get:()=>hidden});
const fake=Object.assign(new EventTarget(),{
  vendorId:0x4c4b,productId:0x4643,productName:'ESP32 RMK Dongle',
  collections:[{usagePage:0xff60,usage:0x61}],
  async open(){this.opened=true;openCount++},async close(){this.opened=false},
  async sendReport(id,packet){
    const kind=String.fromCharCode(packet[4]);
    log.push(kind);
    if(kind==='D'&&packet[0]===3){
      if(!deviceColors||packet.join()!==palettePacket(session.palette.draft,deviceColors).join())badQuery=true;
      deviceColors=session.palette.draft.slice();colorWrites++;
    }else if(kind==='H'){
      if(packet[0]!==2||packet[5]!==63)badQuery=true;
    }else if(kind==='S'&&packet[0]===3){
      if(config){
        const draft=unpackConfig(Array.from(packet.slice(10,26)));
        if(id!==0||profilePacket(draft,config).join()!==packet.join())badQuery=true;
        if(response!=='failed')config=draft;
        writes++;
      }else{
      const m=packet[6];
      if(id!==0||!fixed||m<1||m>60||packet.join(',')!==[3,240,67,78,83,33,m,255^m,73,68,76,69,...Array(20).fill(0)].join(','))badQuery=true;
      writes++;
      if(response!=='failed'&&response!=='mismatch')minutes=m;}
    }else if(id!==0||packet.length!==32||!['X','T','B','S','P','D','V'].includes(kind)||
      packet.join(',')!==[2,240,67,78,kind.charCodeAt(0),63,...Array(26).fill(0)].join(','))badQuery=true;
    if(response==='timeout')return;
    if(response==='busy')throw Error('busy');
    const v=new DataView(packet.slice().buffer);
    if(kind==='V'){
      new Uint8Array(v.buffer).set([49,1,2,3,1,2,3,0,0,0],5);
      new Uint8Array(v.buffer).set(new TextEncoder().encode('LILY58   '),15);
    }else if(kind==='D'&&deviceColors){
      const raw=new Uint8Array(v.buffer),data=colorBytes(deviceColors);
      raw.fill(0,5);raw[5]=49;raw.set(data,8);v.setUint16(22,crc16(data),true);
      if(response==='powerCorrupt')raw[8]^=32;
    }else if(kind==='H'){
      const raw=new Uint8Array(v.buffer);
      raw.fill(0,5);raw[5]=49;v.setUint32(8,1,true);
      v.setUint16(20,0x8000|4110,true);v.setUint16(22,4100,true);v.setUint8(24,89);
      v.setUint16(25,4080,true);v.setUint16(27,4080,true);v.setUint8(29,85);v.setUint16(30,crc16(raw.slice(12,30)),true);
    }else if(kind==='X'){
      v.setUint8(5,49);
      new Uint8Array(v.buffer).set([3,3,3],16);
      v.setUint32(21,clock,true);
      if(response.startsWith('power'))new Uint8Array(v.buffer).set([80,49],30);
      v.setUint8(25,130);v.setUint8(26,130);
      if(response!=='stale')clock+=1300;
      v.setUint8(19,+(response==='sleep'));v.setUint8(20,response==='sleep'?3:0);
      if(fixed)v.setUint8(20,balanced?(response==='sleep'?3:response==='pending'?2:0):0);
      if(response==='sleep')v.setUint8(26, v.getUint8(26)-2);
      if(response==='badStatus')v.setUint8(18,4);
      if(response==='badPrefix')v.setUint8(4,0);
      if(config)v.setUint8(20,response==='sleep'&&!sameConfig(...pair(config))?3:0);
    }else if(kind==='P'){
      v.setUint8(5,49);
      for(const at of [6,19]){
        v.setUint16(at,4110,true);v.setUint16(at+2,4100,true);
        v.setUint8(at+4,89);v.setUint8(at+5,at===6?3:0);v.setUint8(at+6,2);
        v.setUint16(at+7,1,true);v.setUint8(at+9,27);v.setUint8(at+10,8);
      }
      if(response==='powerIdle')v.setUint8(11,1);
      if(/^powerLevel[0-9]+$/.test(response))v.setUint8(10,Number(response.slice(10)));
      if(response==='powerBad')v.setUint8(11,4);
      if(response==='powerStale')v.setUint8(12,95);
    }else if(kind==='S'){
      if(config){
        const m=config.timers[config.mode];
        new Uint8Array(v.buffer).fill(0,5);
        new Uint8Array(v.buffer).set([49,m,response==='failed'?2:0,0,0,+(response==='sleep'),91,81,3,...packConfig(config)],5);
        if(response!=='sleep')v.setUint16(8,m*60,true);
        if(response==='corrupt'||(response==='changed'&&packet[0]===2))v.setUint8(29,v.getUint8(29)^1);
      }else if(fixed){
        const m=packet[0]===3?packet[6]:minutes;
        new Uint8Array(v.buffer).fill(0,5);
        new Uint8Array(v.buffer).set([49,m,response==='failed'?2:0,0,0,+(response==='sleep'),91,81,balanced?2:1],5);
        if(response!=='sleep')v.setUint16(8,m*60,true);
        if(response==='invalid')v.setUint8(6,61);
      }
    }else if(response!=='legacy'){
      v.setUint8(5,49);
      if(kind==='T'){
        v.setUint8(6,+(response==='sleep'));v.setUint8(7,3);
        for(const at of [8,20]){
          const idle=response==='sleep'||(response==='pending'&&at===20);
          v.setUint16(at,idle?16:6,true);v.setUint16(at+2,idle?200:30,true);v.setUint16(at+4,idle?1500:600,true);
          if(fixed){v.setUint16(at,6,true);v.setUint16(at+2,99,true);v.setUint16(at+4,600,true)}
          if(balanced){
            v.setUint16(at,idle?16:12,true);
            v.setUint16(at+2,idle?259:30,true);
            v.setUint16(at+4,idle?1100:600,true);
          }
          if(config){
            const [ms,n,sec]=pair(config)[+idle];
            v.setUint16(at,ms/1.25,true);v.setUint16(at+2,n,true);v.setUint16(at+4,sec*100,true);
            if(response==='wrongSkip'&&at===20)v.setUint16(at+2,n-1,true);
          }
          v.setUint8(at+6,response==='pending'&&at===20?2:1);
        }
        if(response==='badTiming')v.setUint8(14,7);
        if(response==='wrongOrder')v.setUint8(4,88);
      }else{
        new Uint8Array(v.buffer).set([3,3,3,3,4,1],6);
        for(const at of [12,22]){
          v.setUint8(at,5);v.setUint8(at+1,at===12?0:2);
          v.setUint32(at+2,123456+at-(response==='sleep'&&at===22?2:0),true);v.setUint32(at+6,at===12?4294967295:2000,true);
        }
        if(response==='badDiag')v.setUint8(12,10);
        if(response==='securing'){
        new Uint8Array(v.buffer).set([1,3,1,1],6);
        v.setUint8(22,2);
      }
      if(response==='noAuth')v.setUint8(8,1);
        if(response==='badReady')v.setUint8(22,4);
      }
    }
    if(response==='wakeMidRead'&&kind==='X'){
      v.setUint8(19,1);v.setUint8(26,v.getUint8(26)-2);response='active';
    }
    this.dispatchEvent(Object.assign(new Event('inputreport'),{reportId:response==='badID'?1:0,data:v}));
  }
});
hid.requestDevice=async({filters})=>{
  if(filters.length!==1||filters[0].vendorId!==0x4c4b||filters[0].productId!==0x4643||
    filters[0].usagePage!==0xff60||filters[0].usage!==0x61)badQuery=true;
  return response==='cancel'?[]:[fake];
};
Object.defineProperty(navigator,'hid',{value:hid});
</script>"""
TEST = """<script>
(async()=>{
  let passed=0;
  // Keep virtual time from jumping past asynchronous file reads and WebCrypto.
  const heartbeat=setInterval(()=>{},10);
  const check=(ok,name)=>{if(!ok)throw Error(name);passed++};
  const wait=ms=>new Promise(done=>setTimeout(done,ms));
  const connect=async mode=>{response=mode;await $('connect').onclick();await wait(20)};
  const step=async mode=>{response=mode;await poll(session)};
  const hide=value=>{hidden=value;document.dispatchEvent(new Event('visibilitychange'))};
  check(!log.length&&openCount===0,'passive');
  const blank=()=>!current&&!editor&&$('readings').hidden&&$('export').hidden&&$('export').disabled&&
    !$('sides').childElementCount&&!$('uptime').textContent&&!$('rx').textContent&&
    ['dashboard','trial','profiles','sleepPanel','toolbar'].every(id=>!$(id).getClientRects().length);
  check(blank()&&!$('sample')&&$('mode').textContent==='Disconnected','blank startup');
  check(document.documentElement.scrollWidth<=innerWidth,'disconnected viewport');
  check(!document.querySelector('details:not(#release),footer,.hero,.help')&&
    !document.body.innerText.includes('Chrome or Edge'),'compact shell');
  const fixture=(state)=>{
    const idle=state==='sleep',pending=state==='pending';
    const x={saved:3,link:3,sub:3,sleep:+idle,idle:idle?3:pending?2:0,ms:10000,tx:20,scans:0,drops:0};
    const t={sleep:x.sleep,sub:x.sub,links:[0,1].map(i=>{
      const slow=idle||(pending&&i===1);
      return {interval:slow?16:12,latency:slow?259:30,timeout:slow?1100:600,phase:pending&&i===1?2:1};
    })};
    const b={encrypted:3,bonded:3,authenticated:3,ready:3,links:[{stage:5,inputs:2},{stage:5,inputs:2}]};
    return {x,t,b,settings:{minutes:5,sleep:x.sleep,policy:2}};
  };
  check(localPage,'trusted local file');
  check($('preset1').textContent==='Long sleep','neutral long sleep preset');
  check(document.title.startsWith('ESP32 RMK Dongle · ') &&
    document.querySelector('header h1').textContent.trim()==='ESP32 RMK Dongle','project name');
  await connect('legacy');
  check($('trialState').textContent.includes('unavailable')&&!$('minutes').value,'legacy has no invented timer');
  check(log.join('')==='XTBS'&&session&&!current.trial.last.t&&!current.trial.last.b,'legacy fallback');
  await step('legacy');check(log.join('')==='XTBSX','no repeated unsupported commands');
  await $('connect').onclick();check(!session&&!fake.opened&&blank(),'manual close');
  fake.productName='Other';await connect('active');check(!session&&openCount===1,'wrong name');fake.productName='ESP32 RMK Dongle';
  fake.collections[0].usage=0;await connect('active');check(!session&&openCount===1,'wrong collection');fake.collections[0].usage=0x61;
  await connect('cancel');check(!session&&openCount===1&&blank(),'cancel');
  for(const mode of ['badID','badPrefix','badStatus','badTiming','badDiag','noAuth','badReady','wrongOrder','busy']){
    await connect(mode);check(!session&&!fake.opened&&$('message').textContent.length>0,mode);
  }
  deviceColors=palettes[0].slice();
  await connect('powerDisplay');
  check($('firmware').textContent==='LILY58 · Receiver 1.2.3 · Left 1.2.3 · Right —','firmware versions');
  check(!$('display').hidden&&$('saveColors').disabled&&$('colors').childElementCount===7,'display editor');
  check(document.documentElement.scrollWidth<=innerWidth,'palette fits viewport');
  const pixels=()=>$('lcd').getContext('2d').getImageData(0,0,160,80).data;
  // Same live fixture and custom palette as the three-device LCD capture.
  const days=Array.from({length:577},(_,i)=>({index:i,seconds:i*300,sleep:i>288,
    sides:[{filtered:4100-i},{filtered:4050,usb:i===10}]}));
  const stats=batteryStats(days,0);
  check(stats[0].seconds===86400&&stats[0].mv===-288&&stats[1].seconds===86100&&
    stats[1].mv===-287&&batteryStats(days,1)[0].seconds===85800,'two days segregated by power state');
  days[10].start=true;days[20].sides[0]=null;days[30].sides[0].charging=1;
  days[40].index++;days[50].seconds+=90;
  check(batteryStats(days,0)[0].seconds===86400-9*300&&batteryTrend(days).includes('Sleep'),
    'ignore reboot, missing half, charging, skipped record and timestamp gap');
  const lcdSample={x:{sub:3,link:3},power:[{sample:{filtered:4056,level:86,age:1}},{sample:{filtered:4043,level:85,age:1}}]};
  for(const graph of [false,true]){
    previewDisplay({draft:[0x0802,0x2906,0xffff,0xfefc,0xf80f,0xffe0,0x83af],graph,points:[{mv:[4056,4043]}]},lcdSample);
    const rgb=pixels().filter((v,i)=>i%4!==3&&(i<64*160*4||Math.floor(i/4)%160<85));
    const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',rgb)),v=>v.toString(16).padStart(2,'0')).join('');
    check(digest===(graph?'192bf5ccba2ef8f4438ad94f8bec60e541864b2349bcd089184092df3f99f180':
      'd7bcf7cde7b9cbb1b979ff7a5c58b1de6661f3f4b1aa867b7384669f825f720d'),'LCD simulator preview '+graph+' '+digest);
  }
  showDisplay();
  const before=pixels().join();
  $('palettePreset').value='2';$('palettePreset').onchange();
  check(before!==pixels().join()&&!colorWrites,'preset preview only');
  const accent=$('color4');
  accent.value='#10ff70';accent.oninput();
  check($('palettePreset').value==='-1'&&!$('saveColors').disabled,'custom picker');
  check($('dashboard').style.getPropertyValue('--mint')===hex565(palettes[0][4]),'draft stays in preview');
  await step('powerDisplay');
  check(session.palette.draft[4]===rgb565('#10ff70')&&!colorWrites,'poll preserves draft');
  await $('saveColors').onclick();
  check(colorWrites===1&&log.slice(-2).join('')==='DD'&&$('paletteNote').textContent==='Saved and verified','save and verify palette');
  check($('dashboard').style.getPropertyValue('--mint')===hex565(deviceColors[4]),'verified palette on dashboard');
  $('viewGraph').click();await wait(25);
  check(session.palette.points.at(-1).mv.join()==='4100,4080'&&$('viewGraph').getAttribute('aria-pressed')==='true','battery preview uses log');
  $('viewStatus').click();
  let exported=false;
  const click=HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click=function(){exported=this.download.endsWith('.csv')};
  $('historyCsv').click();await wait(25);HTMLAnchorElement.prototype.click=click;
  check(exported&&historyCsv([session.palette.points.at(-1)]).includes('0,1,0,0,4110,4100,89,0,0,4080,4080,85,0,0'),'export voltage history');
  accent.value=$('color0').value;accent.oninput();
  check($('saveColors').disabled,'prevent invisible text');
  $('undoColors').click();
  check(session.palette.draft[4]===deviceColors[4],'reset to persisted color');
  accent.value='#ab2365';accent.oninput();
  deviceColors=palettes[1].slice();await step('powerDisplay');
  check($('saveColors').disabled&&session.palette.conflict,'different editor saved');
  $('undoColors').click();check($('palettePreset').value==='1','reset after conflict');
  await step('powerCorrupt');
  check(!session&&blank()&&$('display').hidden,'reject corrupt palette');
  deviceColors=null;
  await connect('power');
  check($('display').hidden,'older power firmware hides unsupported settings');
  check(log.at(-1)==='P'&&$('sides').innerText.includes('Charging')&&$('sides').innerText.includes('4110 mV'),'live power');
  check($('sides').textContent.includes('4100 mV')&&$('sides').textContent.includes('To sleep · pending'),'health details');
  check(report(current).power[0].loss.reason===8,'controller reason export');
  await step('powerIdle');check($('sides').innerText.includes('USB · no charge signal'),'USB alone does not imply full');
  for(const [level,low] of [[20,false],[19,true],[21,true],[24,true],[25,false],[0,true]]){
    await step('powerLevel'+level);
    const badge=$('sides').firstChild.querySelector('.battery');
    check(badge.textContent==='≈'+level+'%'&&badge.classList.contains('low')===low&&
      !$('sides').lastChild.querySelector('.battery.low'),'independent low warning '+level);
  }
  await step('powerStale');check($('sides').firstChild.innerText.includes('stale')&&!$('sides').firstChild.innerText.includes('4110'),'expired');
  await step('powerLevel22');check(!$('sides').querySelector('.battery.low'),'stale resets warning');
  await step('powerBad');check(!session&&blank(),'reject malformed power flags');
  await connect('timeout');const count=log.length;
  check(session.busy&&blank(),'blank while waiting for first poll');await poll(session);check(count===log.length,'single flight');
  await wait(2220);check(!session&&!fake.opened&&blank(),'timeout closes');
  await connect('stale');await step('stale');check(!session&&blank(),'stale uptime');
  await connect('active');
  check(session&&$('mode').textContent.includes('Live')&&$('title').textContent.includes('ready'),'live');
  check(current.trial.last.b.links[0].ageMs===null&&current.trial.last.b.links[1].inputs===123478,'diagnostics');
  check(!current.trial.wake,'awake alone');
  check(!$('readings').hidden&&!$('export').hidden&&$('sides').children.length===2,'live readings');
  check(!$('metrics').getClientRects().length&&!document.querySelector('.list').getClientRects().length,'diagnostics collapsed');
  check($('sides').innerText.includes('Encrypted')&&$('sides').innerText.includes('7.5 ms'),'visible security and timing');
  await step('securing');check($('detail').innerText.includes('Unencrypted')&&$('detail').getClientRects().length,'visible encryption warning');
  await step('busy');
  check(!session&&blank()&&$('message').textContent.includes('USB request failed'),'USB failure clears readings');
  await connect('active');
  await step('sleep');check(current.trial.idle&&!current.trial.wake,'idle');
  await step('pending');check(current.trial.idle&&!current.trial.wake,'late wake');
  await step('active');check(!!current.trial.wake&&$('trialState').textContent.includes('Verified'),'verified');
  const out=report(current);
  check(out.verification.radioTimingVerified&&out.verification.evidence.sides.join(',')==='Right'&&out.verification.evidence.reports===2,'right wake evidence');
  const clean=fixture('sleep'),quiet=fixture('awake');quiet.x.ms=clean.x.ms+1300;
  const transition=()=>advance(advance(null,clean,0),quiet,1300);
  const result=()=>report({source:'live',trial:transition()}).verification;
  check(result().radioTimingVerified&&!result().verified,'timing only');
  quiet.b.links[0].inputs++;
  check(!result().verified,'no USB progress');
  clean.x.tx=255;quiet.x.tx=1;
  check(result().verified&&result().evidence.sides[0]==='Left'&&result().evidence.reports===2,'left wake and wrap');
  const stale=fixture('pending');stale.x.ms=quiet.x.ms+1300;
  check(!advance(transition(),stale,1300).wake,'timing regressed');
  quiet.b.links[1].inputs++;
  check(result().evidence.sides.length===2,'two sides in sampling window');
  check(out.verification.verified&&out.source==='live'&&!/packet|serial|firmware|vendorId|keyCode/i.test(JSON.stringify(out)),'aggregate report');
  const oldCreate=URL.createObjectURL,oldClick=HTMLAnchorElement.prototype.click;
  let blob,name;URL.createObjectURL=b=>{blob=b;return 'blob:mock'};HTMLAnchorElement.prototype.click=function(){name=this.download};
  $('export').click();
  const savedReport=JSON.parse(await blob.text());
  check(name==='esp32-rmk-dongle-live-report.json'&&savedReport.format==='esp32-rmk-dongle-report-v1'&&savedReport.verification.verified,'report download');
  URL.createObjectURL=oldCreate;HTMLAnchorElement.prototype.click=oldClick;
  $('resetTrial').click();check(!current.trial.wake&&!current.trial.idle,'restart check');
  await step('sleep');hide(true);
  check(!current&&!session.trial&&$('export').disabled&&blank(),'hidden tab');
  response='active';hide(false);await wait(20);check(!current.trial.wake,'resume');
  const init=advance(null,fixture('sleep'),0);
  for(const change of [
    s=>s.x.drops++,s=>s.x.scans++,s=>s.x.ms=1,s=>s.x.sub=1,s=>s.t.sub=1,s=>s.x.link=1,
    s=>s.t.links[1].timeout=601,s=>s.t.links[0].latency=29,s=>s.t.links[1].phase=2,
    s=>s.t.links[1].interval=16,s=>s.t.sleep=1,s=>s.b.ready=1,s=>s.b=null
  ]){
    const s=fixture('awake');s.x.ms+=1000;change(s);check(!advance(init,s,1000).wake,'invalid cycle '+change);
  }
  const awake=fixture('awake');awake.x.ms+=1000;
  check(!advance(init,awake,5000).wake,'polling gap');
  const mixed=fixture('sleep');mixed.t.links[1].interval=160;mixed.t.links[1].latency=20;
  check(!advance(null,mixed,0).idle,'mixed idle');
  const noHost=fixture('sleep');
  for(const row of noHost.t.links){row.interval=160;row.latency=20}
  check(!advance(advance(null,noHost,0),awake,1000).wake,'reject no-host idle');
  const lite=fixture('sleep');lite.b=null;awake.b=null;
  check(advance(advance(null,lite,0),awake,1000).wake,'CNT1 without CNB1');
  hid.dispatchEvent(Object.assign(new Event('disconnect'),{device:fake}));
  check(!session&&!fake.opened&&blank(),'detach');
  check(!badQuery&&!writes&&$('save').disabled,'read-only queries');
  fixed=true;await connect('active');
  check($('minutes').value==='5'&&$('count').textContent==='05:00'&&$('sides').textContent.includes('91%'),'settings and battery');
  check($('save').disabled&&!$('minutes').disabled,'unchanged disabled');
  const chooseTime=m=>{$('minutes').value=m;$('minutes').onchange()};
  chooseTime(10);await step('active');
  check(!writes&&$('minutes').value==='10'&&!$('save').disabled,'draft across polls');
  const inProgress=poll(session);
  await Promise.all([inProgress,$('save').onclick(),$('save').onclick()]);
  check(writes===1&&minutes===10&&current.trial.last.settings.minutes===10&&$('save').disabled&&$('settingNote').textContent.includes('verified'),'single verified save');
  await step('sleep');check(current.trial.idle&&$('count').textContent==='Zzz','fixed asleep');
  await step('active');check(report(current).verification.verified,'fixed wake');
  await step('sleep');await step('wakeMidRead');
  check(report(current).verification.verified,'wake during four-part read');
  await step('sleep');await step('pending');
  await step('active');check(report(current).verification.verified,'confirmed after pending');
  const changed=fixture('awake');changed.x.ms+=1000;changed.settings.minutes=3;
  check(!advance(init,changed,1000).wake,'timer change resets trial');
  const incoherent=fixture('awake');incoherent.x.idle=3;
  check(!confirmed(incoherent,false),'fixed cannot confirm stale slow-link flags');
  const foreign=fixture('awake');foreign.x.saved=0;
  check(!confirmed(foreign,false),'saved and enrolled masks must agree');
  $('showDetails').click();check($('showDetails').ariaExpanded==='true'&&$('metrics').getClientRects().length&&
    $('toolbar').innerText.includes('CNX1')&&$('metrics').innerText.toLowerCase().includes('usb reports'),'open details');
  await step('active');check(getComputedStyle(document.querySelector('.list')).display!=='none','details stay open');
  $('showDetails').click();
  await $('connect').onclick();await connect('active');
  check($('minutes').value==='10'&&$('save').disabled&&writes===1,'reload from device');
  chooseTime(5);response='failed';await $('save').onclick();
  check(!session&&minutes===10&&$('message').textContent.includes('unconfirmed'),'failed save');
  await connect('active');chooseTime(5);response='mismatch';await $('save').onclick();
  check(!session&&minutes===10&&$('message').textContent.includes('readback'),'readback mismatch');
  await connect('invalid');check(!session&&$('save').disabled,'invalid settings');
  check(!badQuery&&writes===3,'strict query and write frames');
  await connect('active');chooseTime(5);
  const reading=poll(session),saving=$('save').onclick();
  hide(true);await Promise.all([reading,saving]);check(writes===3&&!current,'hidden before save cancels write');
  hide(false);await wait(20);check(current.trial.last.settings.minutes===10&&$('save').disabled,'hidden save draft cleared');
  chooseTime(5);response='timeout';const slow=$('save').onclick();
  hid.dispatchEvent(Object.assign(new Event('disconnect'),{device:fake}));
  await slow;check(!session&&$('save').disabled&&writes===4,'detach during save without retry');
  await connect('active');check(writes===4&&$('minutes').value==='5','reopen queries instead of retrying');
  await $('connect').onclick();
  balanced=true;
  await connect('active');
  check(confirmed(current.trial.last,false)&&$('sides').textContent.includes('465 ms'),'balanced active');
  await step('sleep');
  check(current.trial.idle&&$('sides').textContent.includes('5.2 s'),'balanced sleep');
  await step('pending');
  check(current.trial.idle&&!current.trial.wake,'one side awake');
  await step('active');
  check(report(current).verification.verified&&$('trialState').textContent.includes('15 ms'),'both balanced wake');
  await step('sleep');await step('wakeMidRead');
  check(report(current).verification.verified,'balanced transition between HID replies');
  const truncated=fixture('sleep');truncated.t.links[0].latency=3;
  check(!confirmed(truncated,true),'must preserve both bytes of 259 skips');
  const oldIdle=fixture('sleep');oldIdle.t.links[1].latency=200;oldIdle.t.links[1].timeout=1500;
  check(!confirmed(oldIdle,true),'20 ms alone is insufficient');
  chooseTime(6);await $('save').onclick();chooseTime(5);await $('save').onclick();
  check(minutes===5&&writes===6&&!badQuery,'balanced timer save and restore');
  balanced=false;await step('active');
  check(!session,'policy cannot silently change');
  config=defaultConfig();fixed=false;
  await connect('active');
  check(!badQuery&&session&&confirmed(current.trial.last,false)&&!$('profiles').hidden,'profile firmware');
  check($('save').disabled&&$('gapText').textContent.includes('750 ms'),'recommended quiet gap');
  check(!$('detail').innerText&&!$('settingNote').innerText&&!$('modeHelp'),'no duplicate help or status');
  const edit=(id,v)=>{$(id).value=v;$(id).dispatchEvent(new Event('input',{bubbles:true}))};
  const saveNow=async()=>{await $('save').onclick();await wait(20)};
  await step('sleep');await step('active');
  check(report(current).verification.verified,'wake with unchanged timing');
  await step('wrongSkip');
  check(!confirmed(current.trial.last,false)&&!current.trial.wake,'one side with wrong skips');
  await step('active');
  $('preset1').click();check($('minutes').value==='30'&&!$('save').disabled,'factory default');
  await saveNow();
  check(session&&config.mode===1&&writes===7&&$('save').disabled,'save factory');
  await step('sleep');check(confirmed(current.trial.last,true)&&$('sides').textContent.includes('200 ms'),'stock idle');
  await step('active');check(report(current).verification.verified,'stock wake');
  $('preset2').click();check(!$('editTiming').hidden&&$('field1').hidden,'custom fixed');
  $('quickWake').click();
  check($('skip1').value==='19'&&$('ms1').value==='50'&&$('skip0').value==='49'&&
    $('separate').checked&&writes===7&&!$('save').disabled,'quick wake is a draft');
  $('restoreCustom').click();
  edit('skip0','');check($('save').disabled,'empty custom');
  edit('skip0','1.5');check($('save').disabled,'fractional skip');
  edit('skip0',99);edit('sec0',3);check($('save').disabled,'strict timeout equality');
  edit('ms0',20);edit('skip0',50);edit('sec0',4);chooseTime(9);
  $('separate').click();edit('ms1',20);edit('skip1',260);edit('sec1',11);
  check($('save').disabled&&$('gapText').textContent.includes('5.2'),'cap gap');
  edit('skip1',259);
  await step('active');
  check($('minutes').value==='9'&&$('skip1').value==='259'&&!$('save').disabled&&document.documentElement.scrollWidth<=innerWidth,'draft across polls and viewport');
  check($('gapText').textContent.includes('5.2 s')&&$('settingNote').textContent.includes('Unsaved'),'compact custom summary');
  if(innerWidth>=900)check($('trial').getBoundingClientRect().bottom<=768,'desktop controls fit');
  await saveNow();
  check(config.mode===2&&config.timers[2]===9&&config.custom[1][1]===259&&writes===8,'custom save');
  await step('sleep');check(confirmed(current.trial.last,true),'two-byte skips');
  await step('active');check(confirmed(current.trial.last,false),'custom wake');
  $('preset0').click();await saveNow();check(config.mode===0&&config.timers[0]===5,'recommended with own timer');
  $('connect').click();await connect('active');$('preset2').click();
  check($('skip1').value==='259'&&$('minutes').value==='9'&&$('skip0').value==='50','recall custom after reconnect');
  $('restoreCustom').click();
  check($('skip0').value==='49'&&$('minutes').value==='5'&&!$('separate').checked,'reset draft');
  $('discard').click();check($('save').disabled&&config.mode===0&&writes===9,'discard without writing');
  $('preset2').click();config.timers[1]=22;await step('active');
  check($('save').disabled&&$('gapText').textContent.includes('elsewhere'),'stale draft');
  $('discard').click();$('preset1').click();response='failed';await saveNow();
  check(!session&&blank()&&writes===10&&config.mode===0,'profile write failed');
  await connect('active');$('preset1').click();response='changed';await saveNow();
  check(!session&&writes===11&&!badQuery&&$('message').textContent.includes('unconfirmed'),'readback mismatch stops without retry');
  await connect('corrupt');check(!session,'corrupt record rejected');
  // Offline release checks
  check(!$('release').open,'offline file controls start collapsed');
  $('release').open=true;
  const uf2=new Uint8Array(512),dv=new DataView(uf2.buffer);
  [0x0a324655,0x9e5d5157,0x2000,0x1000,256,0,1,0xada52840,0x20040000,0x1009].forEach((word,i)=>dv.setUint32(i*4,word,true));
  dv.setUint32(508,0x0ab16f30,true);
  const choose=(id,file)=>{const dt=new DataTransfer();dt.items.add(file);$(id).files=dt.files;$(id).dispatchEvent(new Event('change'))};
  uf2.set(new TextEncoder().encode('CNX-LTK-NRF-V01!'),64);
  uf2.set([67,51,88,0],80);crypto.getRandomValues(uf2.subarray(84,116));
  const file=filenames.left,sha256=await hexDigest(uf2);
  const manifest=new File([JSON.stringify({format:'esp32-rmk-dongle-release-v1',images:[{role:'left',size:512,sha256,file}]})],'release.json');choose('manifest',manifest);
  choose('images',new File([uf2],file));await $('verify').onclick();
  check($('fileResult').textContent.includes('structure match'),'browser preflight '+$('fileResult').textContent);
  check(!$('images').files.length&&!$('manifest').files.length,'release file handles');
  uf2[120]=1;choose('manifest',manifest);choose('images',new File([uf2],file));await $('verify').onclick();
  check($('fileResult').textContent.includes('mismatch'),'browser hash failure');
  $('clear').click();check(!$('images').files.length&&!$('manifest').files.length&&!$('fileResult').textContent,'clear files');
  // Shared final checks
  check(document.documentElement.scrollWidth<=innerWidth,'overflow');
  clearInterval(heartbeat);document.body.dataset.result='PASS '+passed;
})().catch(e=>document.body.dataset.result='FAIL '+e.message);
</script>"""
hosted = "--pages" in sys.argv
if hosted:
    PAGE = (HERE.parent/"docs/index.html").read_text()
    # Keep the production script and its exact CSP hash. Trust only the two
    # additional test scripts in this in-memory fixture on loopback.
    TEST = TEST[:TEST.index("  // Offline release checks")] + TEST[TEST.index("  // Shared final checks"):]
    for snippet in (SETUP, TEST):
        js = snippet.removeprefix("<script>").removesuffix("</script>")
        h = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
        PAGE = PAGE.replace("script-src ",f"script-src 'sha256-{h}' ")
    assert 'type="file"' not in PAGE
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type","text/html")
            self.end_headers()
            self.wfile.write(html.encode())
        def log_message(self,*args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
    Thread(target=server.serve_forever,daemon=True).start()
html = PAGE.replace("<script>", SETUP + "<script>", 1).replace("</body>", TEST + "</body>")
for width, height in [(390, 844), (1180, 1024)]:
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp, "sim.html")
        page.write_text(html)
        url = f"http://127.0.0.1:{server.server_port}/esp32-rmk-dongle/" if hosted else page.as_uri()
        run = subprocess.run([CHROME, "--headless", "--disable-background-networking", "--disable-sync",
            "--disable-extensions", "--no-first-run", "--no-default-browser-check", "--disable-component-update",
            "--disable-gpu", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", f"--user-data-dir={tmp}/profile",
            f"--window-size={width},{height}", "--virtual-time-budget=60000", "--dump-dom", url],
            capture_output=True, text=True, timeout=40)
        result = re.search(r'<body data-result="([^"]+)"', run.stdout)
        if run.returncode or not result:
            raise RuntimeError(f"Headless test incomplete ({run.returncode}) {run.stderr[-1200:]}")
        print("Pages" if hosted else "Offline", width, result[1])
        if not result[1].startswith("PASS "):
            raise SystemExit(1)
