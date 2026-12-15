// Exercise the packaged receiver against an in-memory device. No hardware access.
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {APP,ID,META,SECTOR,SIZE,SLOTS,STORE,TABLE,align,identity,inspect,selection,sha,verifyRelease} from './core.mjs';
import {checkQuick} from './quick.mjs';
import {bundledImages} from './images.mjs';
import {readFileSync} from 'node:fs';

const {manifest,image}=bundledImages('docs/update');
const files=Object.fromEntries(['app','table','left','right'].map(k=>[k,new Uint8Array(image(k))]));
const release=await verifyRelease(files,manifest);
const mac='02:00:00:00:00:01';
const source=new Uint8Array(SIZE).fill(255);
source.set(readFileSync('dist/secure-templates/receiver/esp32-rmk-dongle.inspect.bin'));
const addresses=randomBytes(18);
for(const i of [5,11,17])addresses[i]|=192;
source.set(identity(addresses,[0,1].map(i=>new Uint8Array([67,51,88,i,...randomBytes(32)]))),ID);
for(const at of [0x9000,STORE,ID+SECTOR])source.set(randomBytes(SECTOR),at);

// Synthetic prior builds. Exercise a previous app larger than the new image too.
function previous(extra) {
  const bytes=Buffer.concat([files.app.subarray(0,-33),Buffer.alloc(extra),files.app.subarray(-33)]);
  let at=24;
  for(let i=1;i<bytes[1];i++)at+=8+bytes.readUInt32LE(at+4);
  bytes.writeUInt32LE(bytes.readUInt32LE(at+4)+extra,at+4);
  bytes[48]^=1;
  bytes[bytes.length-33]^=1;
  createHash('sha256').update(bytes.subarray(0,-32)).digest().copy(bytes,bytes.length-32);
  return new Uint8Array(bytes);
}
const old=previous(0),large=previous(8192);
release.known=[...manifest.known,await sha(old),await sha(large)];

function fixture(seq=1,app=old) {
  const active=(seq-1)%2;
  const data=source.slice(),writes=[],reads=[];
  data.set(app,SLOTS[active]);
  data.set(selection(seq,2),META+active*SECTOR);
  if(seq>1)data.set(selection(seq-1,2),META+(1-active)*SECTOR);
  const device={
    mac:async()=>mac,
    write:async(at,bytes)=>{writes.push(at);data.set(bytes,at);},
    read:async(_,at,n)=>{
      assert.equal(at%SECTOR,0);
      assert.equal(n%SECTOR,0);
      assert(at>=0 && at+n<=SIZE && n>0 && n<=0x300000);
      reads.push([at,n]);
      return data.slice(at,at+n);
    }
  };
  return {data,writes,reads,device,start:()=>checkQuick(device,mac,release,device.read)};
}

for(const [seq,prior] of [[1,old],[2,large],[3,old]]){
  const {data,writes,reads,start}=fixture(seq,prior);
  const before=data.slice(),session=await start();
  assert.deepEqual(writes,[]);
  assert.equal(session.current,false);
  await session.install(()=>{});
  await assert.rejects(session.install(()=>{}),/new quick check/);
  const dest=SLOTS[seq%2],record=META+SECTOR*(seq%2);
  assert.deepEqual(writes,[dest,record]);
  const state=await inspect(data,release);
  assert(state.trial && state.current && state.at===dest && state.seq===seq+1);
  before.set(files.app,dest);
  before.fill(255,dest+files.app.length,dest+align(files.app.length));
  before.set(selection(seq+1),record);
  assert.equal(await sha(data),await sha(before));
  const total=reads.reduce((sum,[,n])=>sum+n,0);
  assert(total<=4*align(Math.max(files.app.length,prior.length))+512*1024);
  if(seq===1)console.log('PASS Quick update read',total,'bytes vs',4*SIZE+align(files.app.length)+SECTOR,'for full update');
}
{
  const {start,writes}=fixture(1,files.app);
  assert.deepEqual(await start(),{current:true});
  assert.deepEqual(writes,[]);
}
for(const fault of [
  d=>d[0]^=1,d=>d[TABLE]^=1,d=>d[TABLE+3072]=0,d=>d[ID]^=1,
  d=>d[SLOTS[0]+150]^=1,d=>d[META+28]^=1,d=>d.fill(255,META,META+8192),
  d=>d.set(selection(1,0),META),d=>d.set(selection(1,1),META),
  d=>d.set(selection(2,2),META),d=>d.set(selection(4,2),META+SECTOR),
  d=>d.set(previous(4096),SLOTS[0]),
  d=>d.fill(255,SLOTS[0]+28,SLOTS[0]+32)
]){
  const {data,start,writes}=fixture();
  fault(data);
  await assert.rejects(start());
  assert.deepEqual(writes,[]);
}
for(const when of ['before','staged']){
  for(const address of [0,0x9000,TABLE,ID,STORE,META,SLOTS[0],null]){
    const {data,device,start,writes}=fixture();
    const session=await start();
    const mutate=()=>{if(address===null)device.mac=async()=>'different';else data[address]^=1;};
    if(when==='before')mutate();
    else {
      const write=device.write;
      device.write=async(...args)=>{await write(...args);mutate();};
    }
    await assert.rejects(session.install(()=>{}));
    assert.deepEqual(writes,when==='before'?[]:[SLOTS[1]]);
  }
}
for(const failure of ['app','selection','short','power loss']){
  const {data,device,start,writes}=fixture();
  const original=device.write;
  device.write=async(at,b)=>{
    await original(at,b);
    if(failure==='power loss')throw Error('disconnected');
    if(failure==='app'||failure==='selection'&&at===META+SECTOR)data[at]^=1;
  };
  if(failure==='short')device.read=async()=>new Uint8Array(4);
  await assert.rejects(async()=>{const session=await start();await session.install(()=>{});});
  assert.deepEqual(writes,failure==='short'?[]:failure==='selection'?[SLOTS[1],META+SECTOR]:[SLOTS[1]]);
}
console.log('PASS both slots, larger prior image, no-op, invalid images, interrupted writes, device and settings changes');
