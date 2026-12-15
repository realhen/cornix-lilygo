// Exercise the published bundle first, then drive the same UI with a disposable flash.
import {info,readback} from './drive_fixture.mjs';
import {chromium} from 'playwright-core';
import {createServer} from 'node:http';
import {bundledImages} from './images.mjs';
import {existsSync,readFileSync as read} from 'node:fs';
import {build} from 'esbuild';
import assert from 'node:assert/strict';
import {identity,halfImage,ID,SIZE,APP,sha,TABLE,SLOTS,META} from './core.mjs';

const dir='docs/update/';
const {manifest,image}=bundledImages(dir);
const pages={'/':read('docs/index.html'),'/update/':read(dir+'index.html'),'/update/installer.js':read(dir+'installer.js')};
const server=createServer((req,res)=>{
  if(!pages[req.url]){res.writeHead(404);res.end();return;}
  res.setHeader('Content-Type',req.url.endsWith('.js')?'text/javascript':'text/html; charset=utf-8');
  res.end(pages[req.url]);
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const base='http://127.0.0.1:'+server.address().port;
const browser=await chromium.launch({executablePath:process.env.CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
try {
  const page=await browser.newPage({acceptDownloads:true});
  page.setDefaultTimeout(20000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  let cancel=false;
  page.on('dialog',d=>cancel?d.dismiss():d.accept());
  for(const width of [390,1180]) {
    await page.setViewportSize({width,height:920});
    await page.goto(base+'/');
    await page.getByRole('link',{name:'Firmware'}).click();
    await page.waitForFunction(()=>document.querySelector('#state').textContent==='Ready to connect.');
    assert(await page.locator('#connect').isEnabled());
    assert(await page.getByRole('button',{name:'Quick update'}).isEnabled());
    assert(await page.getByRole('button',{name:'Full backup & update'}).isEnabled());
    assert.equal(await page.textContent('#latest'),'v'+manifest.version);
    assert.equal(await page.textContent('#halfVersion'),'v'+manifest.halfVersion);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  if(process.env.CAPTURE)await page.screenshot({path:process.env.CAPTURE});
  console.log('PASS real Pages dashboard link, bundled driver, release checks and CSP on mobile and desktop');

  const dist='dist/secure-templates/';
  const bytes=new Uint8Array(SIZE).fill(255);
  bytes.set(read(dist+'receiver/esp32-rmk-dongle.inspect.bin'));
  const addresses=crypto.getRandomValues(new Uint8Array(18));
  for(const i of [5,11,17])addresses[i]|=192;
  bytes.set(identity(addresses,[0,1].map(i=>new Uint8Array([67,51,88,i,...crypto.getRandomValues(new Uint8Array(32))]))),ID);
  const legacy=!!process.env.SYNTHETIC_PR9;
  if(legacy)bytes.set(read(process.env.SYNTHETIC_PR9));
  const prior='dist/browser/previous.app.bin';
  const previous=!legacy && existsSync(prior) && read(prior);
  if(previous) {
    assert(manifest.known.includes(await sha(previous)));
    assert.notEqual(await sha(previous),manifest.app.sha256);
    bytes.fill(255,APP,APP+0x300000);
    bytes.set(previous,APP);
    bytes.set(read('dist/browser/previous.table.bin'),TABLE);
    for(const at of [0x9000,0xe80000,0xf00000])bytes.set(crypto.getRandomValues(new Uint8Array(4096)),at);
  }
  const migration=legacy||!!previous && !Buffer.from(bytes.slice(TABLE,TABLE+3072)).equals(image('table'));
  const stub=`import {sha,selection,META,TABLE,SLOTS} from './core.mjs';
    import table from './table.img';
    import app from './app.img';
    import manifest from './release.json';
    export async function connect(){
      const data=Uint8Array.from(atob(window.fixture),x=>x.charCodeAt(0));
      window.hashRegion=(start,length)=>sha(data.subarray(start,start+length));
      if(window.quickCase){
        data.set(table,TABLE);
        data.set(selection(1,window.quickCase==='pending'?1:2),META);
        const prior=app.slice();
        if(window.quickCase!=='current'){
          prior[48]^=1;prior[prior.length-33]^=1;
          prior.set(new Uint8Array(await crypto.subtle.digest('SHA-256',prior.slice(0,-32))),prior.length-32);
          manifest.known.push(await sha(prior));
        }
        data.set(prior,SLOTS[0]);
      } else if(!window.legacy && !window.previous){
      const modified=data.subarray(65536,65536+app.length);
      modified[200]^=4;modified[modified.length-33]^=4;
      modified.set(new Uint8Array(await crypto.subtle.digest('SHA-256',modified.slice(0,-32))),modified.length-32);
      manifest.known.push(await sha(modified));
      }
      window.writes=[];window.reads=[];
      let reads=0;
      return {mac:async()=>'02:00:00:00:00:01',close:async()=>{window.portClosed=true;},
        read:async(i,n,packet)=>{
          window.reads.push([i,n]);
          if(++reads===window.failRead){
            packet(n/4);
            await new Promise(resolve=>window.stopStream=resolve);
            throw Error('Serial data stream stopped: Possible serial noise or corruption.');
          }
          packet?.(n);
          return data.slice(i,i+n);
        },
        write:async(i,a)=>{
          window.writes.push(i);data.set(a,i);
          if(window.quickCase==='corrupt')data[i]^=1;
        }};
    }`;
  const result=await build({entryPoints:['installer/ui.mjs'],bundle:true,write:false,
    plugins:[{name:'fake',setup(b){
      b.onLoad({filter:/serial\.mjs$/},()=>({contents:stub,resolveDir:process.cwd()+'/installer'}));
      b.onResolve({filter:/^\.\/(left|right|profiles)\.img$/},args=>({path:args.path.slice(2,-4),namespace:'published'}));
      b.onLoad({filter:/.*/,namespace:'published'},args=>({contents:image(args.path),loader:'binary'}));
      b.onResolve({filter:/\.img$/},args=>{
        const name=args.path.slice(2,-4);
        return {path:process.cwd()+'/'+dist+'receiver/esp32-rmk-dongle.'+name+'.bin'};
      });
      b.onResolve({filter:/release\.json$/},()=>({path:process.cwd()+'/'+dir+'manifest.json'}));
      b.onLoad({filter:/\.bin$/},args=>({contents:read(args.path),loader:'binary'}));
    }}]});
  pages['/update/installer.js']=result.outputFiles[0].contents;
  const hash=Buffer.from(await crypto.subtle.digest('SHA-256',pages['/update/installer.js'])).toString('base64');
  pages['/update/']=pages['/update/'].toString().replaceAll(/sha256-[A-Za-z0-9+/=]+/g,'sha256-'+hash);
  if(legacy)await page.addInitScript(()=>{window.showDirectoryPicker=undefined;});
  await page.reload();
  await page.evaluate(flags=>Object.assign(window,flags),{legacy,previous:!!previous});
  const hashRegion=(start,length)=>page.evaluate(([s,n])=>window.hashRegion(s,n),[start,length]);
  await page.evaluate(b=>window.fixture=b,Buffer.from(bytes).toString('base64'));
  if(!legacy){
    const quick=async kind=>{
      await page.evaluate(value=>window.quickCase=value,kind);
      await page.click('#quick');
      await page.waitForSelector('#quickPanel');
      assert(await page.isHidden('#device')&&await page.isHidden('#halves'));
      assert(await page.evaluate(()=>window.writes.length===0&&window.reads.every(([,n])=>n<0x1000000)));
    };
    await quick('current');
    assert.match(await page.textContent('#quickTitle'),/Up to date/);
    assert(await page.isHidden('#quickInstall'));
    await page.click('#close');
    await quick('pending');
    assert.match(await page.textContent('#quickNote'),/Trial pending/);
    assert(await page.isHidden('#quickInstall'));
    await page.click('#close');
    await quick('corrupt');
    await page.click('#quickInstall');
    await page.waitForSelector('#quick');
    assert.match(await page.textContent('#state'),/Quick update interrupted/);
    assert.deepEqual(await page.evaluate(()=>window.writes),[SLOTS[1]]);
    await quick('update');
    await page.setViewportSize({width:390,height:920});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.match(await page.textContent('#quickNote'),/No new backup/);
    if(process.env.QUICK_CAPTURE)await page.screenshot({path:process.env.QUICK_CAPTURE,fullPage:true});
    cancel=true;
    await page.click('#quickInstall');
    await page.waitForFunction(()=>!document.querySelector('#quickInstall').disabled);
    assert.deepEqual(await page.evaluate(()=>window.writes),[]);
    cancel=false;
    await page.click('#quickInstall');
    await page.waitForFunction(()=>document.querySelector('#state').textContent==='Trial written and verified.');
    assert.deepEqual(await page.evaluate(()=>window.writes),[SLOTS[1],META+4096]);
    assert.equal(await hashRegion(SLOTS[1],manifest.app.size),manifest.app.sha256);
    assert(await page.evaluate(()=>window.reads.every(([,n])=>n<0x1000000)));
    assert(await page.isHidden('#quickInstall')&&await page.isHidden('#useFull'));
    await page.click('#close');
    await page.evaluate(()=>window.quickCase=null);
    await page.setViewportSize({width:1180,height:920});
    console.log('PASS quick mode, current release, pending trial, failed readback, cancel and verified activation');
    for(const pass of [1,2]){
      await page.evaluate(n=>{window.failRead=n;window.stopStream=null;window.portClosed=false;},pass);
      await page.click('#connect');
      await page.waitForFunction(()=>window.stopStream && document.querySelector('#amount').textContent.startsWith('25%'));
      assert.match(await page.textContent('#amount'),/4.00 MiB .* 16.00 MiB/);
      assert.match(await page.textContent('#speed'),/KiB.s avg/);
      assert.equal(await page.locator('#progress').evaluate(el=>el.value),0.25);
      if(pass===1) {
        await page.waitForFunction(()=>document.querySelector('#elapsed').textContent.includes('left this pass'));
        if(process.env.READ_CAPTURE)await page.locator('section').first().screenshot({path:process.env.READ_CAPTURE});
        await page.waitForFunction(()=>document.querySelector('#activity').textContent.includes('Waiting for USB'));
        assert.doesNotMatch(await page.textContent('#elapsed'),/left this pass/);
        await page.setViewportSize({width:390,height:920});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
        if(process.env.STALL_CAPTURE)await page.locator('section').first().screenshot({path:process.env.STALL_CAPTURE});
      }
      await page.evaluate(()=>window.stopStream());
      await page.waitForFunction(()=>!document.querySelector('#connect').disabled);
      assert((await page.textContent('#state')).includes('pass '+pass+' of 2 stopped. USB timed out'));
      assert.match(await page.textContent('#state'),/No flash writes started/);
      assert(await page.isVisible('#metrics') && await page.isHidden('#device'));
      assert(await page.isDisabled('#install'));
      assert(await page.evaluate(()=>window.portClosed && window.writes.length===0));
    }
    await page.setViewportSize({width:1180,height:920});
    await page.evaluate(()=>window.failRead=0);
    console.log('PASS live read metrics, stall warning, failed passes 1 and 2, safe disconnect and retry');
  }
  await page.click('#quick');
  await page.waitForSelector('#useFull');
  assert.match(await page.textContent('#quickTitle'),/unavailable/);
  assert(await page.isHidden('#quickInstall'));
  assert(await page.evaluate(()=>!window.writes.length&&window.reads.every(([,n])=>n<0x1000000)));
  await page.click('#useFull');
  await page.waitForSelector('#backup');
  assert(await page.evaluate(()=>window.reads.filter(([,n])=>n===0x1000000).length===2));
  assert(await page.isHidden('#quickPanel'));
  assert(await page.isHidden('#metrics'));
  if(legacy)assert.equal(await page.textContent('#mode'),'One-time migration');
  if(legacy && process.env.MIGRATION_CAPTURE)await page.screenshot({path:process.env.MIGRATION_CAPTURE,fullPage:true});
  assert(await page.isDisabled('#install'));
  await page.fill('#pass','test-backup-1234');
  const download=async sel=>(await Promise.all([page.waitForEvent('download'),page.click(sel)]))[0];
  const file=await (await download('#backup')).path();
  const select=async sel=>{
    const [chooser]=await Promise.all([page.waitForEvent('filechooser'),page.click(sel)]);
    await chooser.setFiles(file);
  };
  await select('#verify');
  if(previous)assert.equal(await page.textContent('#mode'),'Update available');
  await page.click('#install');
  await page.waitForSelector('#halves');
  assert.deepEqual(await page.evaluate(()=>window.writes),legacy?[ID,TABLE,SLOTS[0],META]:migration?[TABLE,SLOTS[0],META]:[SLOTS[0],META]);
  assert.equal(await hashRegion(SLOTS[0],manifest.app.size),manifest.app.sha256);
  assert.equal(await page.textContent('#mode'),'Trial pending · boot normally');
  if(previous) {
    for(const [start,end] of [[0,TABLE],[0x9000,SLOTS[0]],[META+4096,SIZE]])
      assert.equal(await hashRegion(start,end-start),await sha(bytes.subarray(start,end)));

  }
  await page.click('#halves summary');
  assert(await page.isHidden('#pair'));
  assert.equal(await page.locator('#board option').count(),manifest.keyboards.length+1);
  await page.selectOption('#board','lily58');
  assert(await page.isHidden('#flashLeft') && await page.isHidden('#flashRight'));
  const board=manifest.keyboards.find(b=>b.name==='lily58');
  for(const [side,name] of ['left','right'].entries()){
    const saved=await download('#'+name);
    assert.equal(saved.suggestedFilename(),'lily58-'+name+'-v'+manifest.halfVersion+'.uf2');
    const {offset,size}=board[name];
    const template=new Uint8Array(image('profiles').subarray(offset,offset+size));
    const delivered=read(await saved.path());
    if(!legacy)assert.deepEqual(delivered,Buffer.from(halfImage(template,bytes.slice(ID,ID+4096),side)));
  }
  console.log('PASS profile selection and both private Lily58 UF2s');
  await page.selectOption('#board','cornix');
  const downloads=[];
  for(const name of ['left','right']) {
    const saved=await download('#'+name);
    assert.equal(saved.suggestedFilename(),'cornix-'+name+'-v'+manifest.halfVersion+'.uf2');
    downloads.push(read(await saved.path()));
  }
  if(legacy){
    assert(await page.isHidden('#flashLeft') && await page.isHidden('#flashRight'));
    assert.match(await page.textContent('#directHelp'),/downloads below/);
  } else {
    // The picker is synthetic. All other directory, file and stream operations
    // here use real Chromium handles on a disposable origin-private filesystem.
    await page.evaluate(async info=>{
      const root=await navigator.storage.getDirectory();
      const dir=await root.getDirectoryHandle('cornix',{create:true});
      window.putFile=async(name,bytes)=>{
        const handle=await dir.getFileHandle(name,{create:true});
        const stream=await handle.createWritable();
        await stream.write(bytes);
        await stream.close();
      };
      await window.putFile('INFO_UF2.TXT',info);
      window.showDirectoryPicker=async opts=>{
        if(!navigator.userActivation.isActive || opts.mode!=='readwrite')throw Error('Missing user gesture or permission');
        return dir;
      };
    },info);
    const choose=async side=>{
      await page.click(side?'#flashRight':'#flashLeft');
      await page.waitForFunction(()=>!document.querySelector('#flashLeft').disabled);
    };
    for(const [side,image] of downloads.entries()){
      const result=side?'#rightResult':'#leftResult';
      const current=readback(image);
      current[32]^=1;
      const mount=()=>page.evaluate(async data=>window.putFile('CURRENT.UF2',
        Uint8Array.from(atob(data),x=>x.charCodeAt(0))),Buffer.from(current).toString('base64'));
      await mount();
      await choose(1-side);
      assert.match(await page.textContent(side?'#leftResult':'#rightResult'),/Wrong half/);
      await choose(side);
      assert.match(await page.textContent(result),/UF2 sent/);
      current[32]^=1;
      await mount();
      await choose(side);
      assert.match(await page.textContent(result),/No write needed/);
    }
    const hashes=await page.evaluate(async()=>{
      const dir=await (await navigator.storage.getDirectory()).getDirectoryHandle('cornix');
      const files={};
      for await(const [name,file] of dir.entries()){
        if(['CURRENT.UF2','INFO_UF2.TXT'].includes(name))continue;
        const data=await (await file.getFile()).arrayBuffer();
        const hash=await crypto.subtle.digest('SHA-256',data);
        files[name]=Array.from(new Uint8Array(hash));
      }
      return files;
    });
    assert.equal(Object.keys(hashes).length,2);
    for(const [side,uf] of downloads.entries()){
      const key=Object.keys(hashes).find(n=>n.startsWith(side?'R':'L'));
      assert.deepEqual(hashes[key],Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',uf))));
    }
    const left=readback(downloads[0]);
    await page.evaluate(async b=>window.putFile('CURRENT.UF2',Uint8Array.from(atob(b),v=>v.charCodeAt(0))),
      Buffer.from(left).toString('base64'));
    await choose(0);
    for(const width of [390,1180]) {
      await page.setViewportSize({width,height:920});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    if(process.env.DRIVE_CAPTURE)await page.locator('#halves').screenshot({path:process.env.DRIVE_CAPTURE});
    console.log('PASS Chromium file streams for both sides, matching downloads, readback and wrong-side rejection');
  }

  await page.fill('#pass','test-backup-1234');
  await page.click('#restorePanel summary');
  await select('#load');
  await page.click('#restore');
  await page.waitForFunction(()=>document.querySelector('#state').textContent.startsWith('Firmware restored'));
  assert.deepEqual(await page.evaluate(()=>window.writes),legacy?[ID,TABLE,SLOTS[0],META,META,TABLE,SLOTS[0]]:migration?[TABLE,SLOTS[0],META,META,TABLE,SLOTS[0]]:[SLOTS[0],META,META]);
  if(previous) {
    assert.equal(await hashRegion(APP,previous.length),await sha(previous));
    console.log('PASS published app upgrade and rollback, identity, settings and history preserved');
  }
  if(!legacy) {
    // The third read is the last check before writing. The fourth is the
    // first write readback. Only the latter requires recovery guidance.
    for(const number of [3,4]) {
      await page.evaluate(n=>{window.failRead=n;window.stopStream=null;},number);
      await page.click('#connect');
      await page.waitForSelector('#backup');
      await page.fill('#pass','test-backup-1234');
      await select('#verify');
      await page.click('#install');
      await page.waitForFunction(()=>!!window.stopStream);
      await page.evaluate(()=>window.stopStream());
      await page.waitForFunction(()=>!document.querySelector('#connect').disabled);
      const message=await page.textContent('#state');
      assert.equal(message.includes('No flash writes started'),number===3);
      assert.equal(message.includes('recover using your saved backup'),number===4);
      assert.deepEqual(await page.evaluate(()=>window.writes),number===3?[]:[migration?TABLE:SLOTS[0]]);
    }
    console.log('PASS safe pre-write retry and distinct post-write recovery');
  }
  assert.deepEqual(errors,[]);
  console.log(legacy?"PR 9 migration":"Routine app update",'PASS simulated USB, encrypted download and reselect, update, both UF2 downloads and rollback');
} finally {
  await browser.close();
  server.close();
}
