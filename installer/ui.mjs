import {SIZE,check,equal,verifyRelease,inspect,verifyBoard,updatePlan,rollbackPlan,apply,sha} from './core.mjs';
import {seal,openBackup} from './backup.mjs';
import {flashHalf} from './drive.mjs';
import {trackRead} from './progress.mjs';
import {checkQuick} from './quick.mjs';
import {connect} from './serial.mjs';
import manifest from './release.json';
import app from './app.img';
import table from './table.img';
import left from './left.img';
import right from './right.img';
import profiles from './profiles.img';
import {keyboardImage} from './keyboard.mjs';

const $=id=>document.getElementById(id);
let quickSession=null,quickWrite=false;
let release,port,mac,flash,state,restoreFile,verified=false,busy=false,writing=false;
function status(text,error=false) {
  $('state').textContent=text;
  $('state').classList.toggle('error',error);
}
function render() {
  $('paths').hidden=!!port;
  $('connected').hidden=!port;
  $('quickPanel').hidden=!quickSession;
  $('quickActions').hidden=!quickSession?.install;
  $('useFull').hidden=!quickSession || !!quickSession.staged;
  $('device').hidden=!flash;
  $('normal').hidden=!state;
  $('install').hidden=!!state?.current;
  $('halves').hidden=!state?.current;
  for(const el of document.querySelectorAll('button,input')) el.disabled=busy;
  $('board').disabled=busy;
  $('quickInstall').disabled=busy||!quickSession?.install;
  $('quick').disabled=$('connect').disabled=busy||!release||!navigator.serial;
  $('install').disabled=busy||!verified||state?.current;
  $('restore').disabled=busy||!restoreFile;
  $('progress').hidden=!busy && $('metrics').hidden;
}
async function disconnect() {
  const old=port;
  port=mac=state=flash=restoreFile=quickSession=null;
  quickWrite=false;
  $('board').value='';
  showDriveOptions();
  verified=false;
  $('pass').value=$('file').value=$('next').textContent='';
  $('leftResult').textContent=$('rightResult').textContent='';
  $('restorePanel').open=$('halves').open=false;
  if(old) await old.close();
}
async function task(fn) {
  if(busy)return;
  busy=true;
  $('metrics').hidden=true;
  $('progress').removeAttribute('value');
  render();
  try {await fn();}
  catch(error) {
    const recovery=writing,quickRecovery=quickWrite;
    const readFailed=error instanceof ReadError;
    if(recovery || readFailed || !flash) await disconnect();
    if(quickRecovery) {
      status('Quick update interrupted. Reconnect normally without BOOT and check the version. If USB does not return, replug once more for rollback. Use Full backup for recovery.',true);
    } else if(recovery) {
      status((readFailed?error.message+' ':'')+'Write interrupted or verification failed. Re-enter BOOT mode and recover using your saved backup.',true);
    } else if(readFailed) {
      status(error.message+' No flash writes started. Replug the LilyGO with BOOT held, release it and reconnect.',true);
    } else status(error.name==='NotFoundError'?'No port selected.':error.message,true);
  } finally {busy=writing=false;render();}
}
function save(name,data) {
  const url=URL.createObjectURL(new Blob([data],{type:'application/octet-stream'}));
  const link=document.createElement('a');
  link.href=url; link.download=name; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),60000);
}
function describe() {
  $('mac').textContent=mac;
  $('mode').textContent=state?.trial?'Trial pending · boot normally':state?.current?'Up to date · v'+release.version:
    state?.legacy?'One-time migration':state?'Update available':'Recovery only';
  $('description').textContent=state?.trial?'Reconnect without BOOT and keep USB connected for 10 seconds. An unconfirmed trial rolls back on the next reset.':state?.legacy?
    'Adds identity storage, history and trial app slots. Keep power connected through the partition table update. Verify a backup first.':
    state?.current?'Choose your keyboard below to get matching half firmware.':
    state?.migrateTable?'Adds two app slots and retains the current receiver as fallback. Verify your backup first.':
    state?'Writes the inactive slot and changes the boot selection. Save and verify a backup first.':
    'No installation is available. Recovery requires a valid backup from this same receiver.';
  $('install').textContent=state?.legacy?'Migrate and install':'Install update';
}
class ReadError extends Error {}
async function readReceiver(label,at=0,length=SIZE) {
  status(label);
  const tracker=trackRead(length);
  let ok=false;
  try {
    const bytes=await port.read(at,length,tracker.packet);
    ok=true;
    return bytes;
  } catch(error) {
    const reason=/serial data stream stopped|no serial data received/i.test(error.message)?
      'USB timed out waiting for data.':error.message;
    throw new ReadError(label+' stopped. '+reason);
  } finally {
    tracker.finish(ok);
  }
}
async function openPort(){
  status('Checking chip and flash…');
  port=await connect();
  mac=await port.mac();
}
async function fullBackup(){
  quickSession=null;
  render();
  const first=await readReceiver('Reading receiver · pass 1 of 2');
  await verifyBoard(first);
  const second=await readReceiver('Comparing backup · pass 2 of 2');
  check(equal(first,second) && mac===await port.mac(),'Flash reads differ. Reconnect and try again.');
  flash=first;
  try {
    state=await inspect(flash,release);
    status('Two full flash reads match. No changes made.');
  } catch(error) {status(error.message,true);}
  describe();
}
$('connect').onclick=()=>task(async()=>{await openPort();await fullBackup();});
$('useFull').onclick=()=>task(fullBackup);
const trialNote='Reconnect without BOOT and stay connected for 10 seconds. Check the dashboard version after a second normal restart.';
$('quick').onclick=()=>task(async()=>{
  await openPort();
  render();
  $('quickMac').textContent=mac;
  try {
    quickSession=await checkQuick(port,mac,release,readReceiver);
  } catch(error) {
    if(error instanceof ReadError)throw error;
    quickSession={};
    $('quickTitle').textContent='Quick update unavailable';
    $('quickNote').textContent=error.message;
    status('No changes made.');
    return;
  }
  $('quickTitle').textContent=quickSession.current?'Up to date · v'+release.version:'Quick update · v'+release.version;
  $('quickNote').textContent=quickSession.current?'No update needed. Disconnect and replug normally.':
    'Installs to the inactive slot. Keep your existing recovery backup. No new backup will be created.';
  $('quickInstall').textContent='Install v'+release.version;
  status('Confirmed receiver firmware and settings. No changes made.');
});
$('quickInstall').onclick=()=>task(async()=>{
  if(!quickSession?.install)return;
  if(!confirm('Install v'+release.version+' on '+mac+' without a new backup? Keep USB connected.'))return;
  await quickSession.install(label=>{
    quickWrite=writing=true;
    $('progress').removeAttribute('value');
    status(label);
  });
  quickWrite=writing=false;
  quickSession={staged:true};
  $('quickTitle').textContent='Trial pending · v'+release.version;
  $('quickNote').textContent=trialNote;
  status('Trial written and verified.');
});
$('close').onclick=()=>task(async()=>{
  await disconnect();
  status('Disconnected. Unplug for five seconds and reconnect without BOOT.');
});
$('backup').onclick=()=>task(async()=>{
  const data=await seal(flash,mac,$('pass').value);
  save('LilyGO-'+new Date().toISOString().replace(/[:.]/g,'-')+'.lgobak',data);
  $('next').textContent='Click Verify saved file and select the backup you just downloaded.';
  status('Backup prepared. Check the downloaded copy before installation.');
});
$('pass').oninput=()=>{verified=false;restoreFile=null;render();};
function choose(restore) {
  const file=$('file');
  file.value='';
  file.onchange=()=>task(async()=>{
    const selected=file.files[0];
    if(!selected)return;
    check(selected.size===SIZE+52,'Invalid backup size.');
    const saved=await openBackup(new Uint8Array(await selected.arrayBuffer()),mac,$('pass').value);
    if(restore) {
      await rollbackPlan(flash,saved,release);
      restoreFile=saved;
      status('Recovery file verified. Restore firmware will replace the installed app.');
    } else {
      check(equal(saved,flash),'Select a fresh backup of this exact receiver state.');
      verified=true;
      $('next').textContent='Backup verified. Keep the receiver connected during installation.';
      status('Ready to install v'+release.version+'.');
    }
  });
  restoreFile=null;
  verified=false;
  render();
  file.click();
}
$('verify').onclick=()=>choose(false);
$('load').onclick=()=>choose(true);
async function install(restore) {
  const plan=restore?await rollbackPlan(flash,restoreFile,release):updatePlan(state,release);
  check(restore?restoreFile:verified && plan.length,'Verify a backup first.');
  const warning=!restore&&state.migrateTable?' This updates the partition table. An interruption can require manual recovery.':'';
  if(!confirm((restore?'Restore the previous firmware':'Install v'+release.version)+' on '+mac+'? Keep USB connected.'+warning))return;
  check(equal(flash,await readReceiver('Rechecking receiver before writing')),
    'Device contents changed. Disconnect and start again.');
  $('progress').removeAttribute('value');
  writing=true;
  await apply(port,plan,mac,label=>{
    $('progress').removeAttribute('value');
    status(label);
  },(at,length)=>readReceiver('Checking written data',at,length));
  for(const [at,bytes] of plan) flash.set(bytes,at);
  const result=await readReceiver('Verifying firmware, settings and untouched regions');
  // Erase padding at the end of the application belongs to the replaced app.
  for (const [at,bytes] of plan) flash.fill(255,at+bytes.length,at+Math.ceil(bytes.length/4096)*4096);
  check(equal(result,flash),'Readback does not match.');
  writing=false;
  if(restore) {
    await disconnect();
    status('Firmware restored and verified. Unplug for five seconds and reconnect without BOOT.');
  } else {
    state=await inspect(result,release);
    check(state.current,'Unexpected installed version.');
    verified=false;
    flash=result;
    $('pass').value=$('next').textContent='';
    describe();
    status('Trial written and verified. '+trialNote);
  }
}
$('install').onclick=()=>task(()=>install(false));
$('restore').onclick=()=>task(()=>install(true));
function showDriveOptions() {
  const board=selectedBoard();
  $('pair').hidden=!board;
  $('leftResult').textContent=$('rightResult').textContent='';
  const direct=board?.name==='cornix';
  $('directHelp').hidden=!direct;
  $('boardHelp').textContent=!board?'Choose the matching PCB and controller to generate private firmware for one pair.':
    direct?'Cornix LP · nRF52840 · 50 keys':
      board.label+' · '+board.keys+' keys · nice!nano v2 only. Verify the wiring and a no-SoftDevice bootloader with app start 0x1000. Download both UF2s and copy one per side. Never reuse this pair’s keys on another keyboard.';
  const enabled=direct && typeof window.showDirectoryPicker==='function';
  $('flashLeft').hidden=$('flashRight').hidden=!enabled;
  if(direct&&!enabled)$('directHelp').textContent='This browser cannot write directly to a drive. Use the UF2 downloads below.';
}
function selectedBoard(){
  return manifest.keyboards.find(board=>board.name===$('board').value);
}
for(const board of manifest.keyboards) {
  $('board').add(new Option(board.label+' · '+board.keys+' keys',board.name));
}
$('board').onchange=showDriveOptions;
showDriveOptions();

async function writeHalf(name,side) {
  check(selectedBoard()?.name==='cornix','Direct writing requires a recognized Cornix drive.');
  const output=$(name+'Result');
  function note(text,warn=false) {
    output.textContent=text;
    output.classList.toggle('warn',warn);
  }
  let selected=false;
  try {
    // Must run within the original click, before any async serial checks.
    const dir=await window.showDirectoryPicker({mode:'readwrite',id:'cornix-half'});
    selected=true;
    note('Checking the drive and pairing record…');
    const result=await flashHalf({
      dir,release,id:state.id,side,
      verifyReceiver:async()=>check(state.current && mac===await port.mac(),'Reconnect the updated receiver.'),
      approve:drive=>confirm('Flash the '+name.toUpperCase()+' half with v'+release.halfVersion+' on “'+drive+'”? Confirm this is the mounted Cornix drive, not a backup folder.'),
      started:()=>{writing=true;note('Writing firmware… Keep the half connected.');}
    });
    const messages={
      verified:'Verified v'+release.halfVersion+' on this half. No write needed.',
      cancelled:'Cancelled. No firmware was written.',
      sent:'UF2 sent. Wait for ejection and check the version on the dashboard.',
      uncertain:'The drive disconnected or the write failed. Check the dashboard version before retrying. If unchanged, use drag and drop.'
    };
    note(messages[result],result==='uncertain');
  } catch(error) {
    if(!selected && error.name==='AbortError')return note('Selection cancelled. No firmware was written.');
    const message=error.name==='NotFoundError'?'Select the cornix drive containing INFO_UF2.TXT and CURRENT.UF2.':
      error instanceof DOMException?'Cannot access this drive. Allow read and write access or use drag and drop.':error.message;
    note(message,true);
  } finally {
    writing=false;
  }
}
for (const [side,name] of ['left','right'].entries()) {
  $(side?'flashRight':'flashLeft').onclick=()=>task(()=>writeHalf(name,side));
  $(name).onclick=()=>task(async()=>{
    check(state.current && mac===await port.mac(),'Reconnect the updated receiver.');
    const board=selectedBoard();
    check(board,'Choose a keyboard.');
    if(confirm('Save the private '+board.label+' '+name.toUpperCase()+' file? Confirm the PCB, bootloader and side match.'))
      save(board.name+'-'+name+'-v'+release.halfVersion+'.uf2',await keyboardImage(release,profiles,board,state.id,side));
  });
}
window.addEventListener('beforeunload',e=>{if(writing){e.preventDefault();e.returnValue=true;}});
window.addEventListener('pagehide',()=>{if(!writing)void disconnect();});
navigator.serial?.addEventListener('disconnect',event=>{
  if(port?.device===event.target && !busy) $('close').click();
});
task(async()=>{
  check(window.top===window && window.isSecureContext,'Open the updater in a secure top-level tab.');
  check(location.origin==='https://realhen.github.io' && /^\/esp32-rmk-dongle\/update\/(index\.html)?$/.test(location.pathname) ||
    ['localhost','127.0.0.1'].includes(location.hostname),'Open the official installer or localhost.');
  release=await verifyRelease({app,table,left,right},manifest);
  check(profiles.length===manifest.profiles.size && await sha(profiles)===manifest.profiles.sha256,
    'Invalid keyboard profiles. Reload the updater.');
  release.known=manifest.known;
  $('halfVersion').textContent='v'+release.halfVersion;
  $('latest').textContent='v'+manifest.version;
  if(navigator.serial)status('Ready to connect.');
  else status('Web Serial is unavailable. Use desktop Chrome or Edge with serial access enabled.',true);
});
