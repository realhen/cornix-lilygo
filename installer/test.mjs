import assert from 'node:assert/strict';
import {readFileSync as read} from 'node:fs';
import {bundledImages} from './images.mjs';
import {randomBytes} from 'node:crypto';
import {apply,identity,halfImage,verifyRelease,inspect,updatePlan,rollbackPlan,APP,ID,TABLE,SIZE,sha} from './core.mjs';
import {openBackup,seal} from './backup.mjs';

const rx='dist/secure-templates/receiver/esp32-rmk-dongle.';
const bytes=p=>new Uint8Array(read(p));
const {manifest,image}=bundledImages('docs/update');
assert.equal(manifest.halfVersion,read('installer/HALF_VERSION','utf8').trim());
assert.equal(manifest.version,read('installer/VERSION','utf8').trim());
const release=await verifyRelease({app:bytes(rx+'app.bin'),table:bytes(rx+'table.bin'),
  left:new Uint8Array(image('left')),right:new Uint8Array(image('right'))},manifest);
release.known=manifest.known;
const mac='02:00:00:00:00:01';
const password='disposable simulation';
const addresses=randomBytes(18);
for(const end of [5,11,17]) addresses[end]|=192;
const records=[0,1].map(i=>new Uint8Array([67,51,88,i,...randomBytes(32)]));
const id=identity(addresses,records);
const flash=new Uint8Array(SIZE).fill(255);
flash.set(bytes(rx+'inspect.bin'));
flash.set(id,ID);
flash.set(randomBytes(65536),0xf00000);
flash.set(randomBytes(4096),0x9000);
const state=await inspect(flash,release);
assert(state.current);
assert.deepEqual(updatePlan(state,release),[]);
for(const i of [0,1]){
  const uf=halfImage(i?release.right:release.left,id,i);
  const app=Buffer.concat(Array.from({length:uf.length/512},(_,j)=>uf.slice(j*512+32,j*512+288)));
  assert(app.includes(records[i])&&!app.includes(records[1-i]));
  assert(app.includes(addresses.slice(0,6))&&app.includes(addresses.slice(6+i*6,12+i*6)));
  assert(!app.includes(addresses.slice(12-i*6,18-i*6)));
}
for(const at of [0,TABLE,APP+2048,ID+31]) {
  const damaged=flash.slice();
  damaged[at]^=1;
  await assert.rejects(inspect(damaged,release));
}
const backup=await seal(flash,mac,password);
const restored=await openBackup(backup,mac,password);
assert(restored.every((b,i)=>b===flash[i]));
await assert.rejects(openBackup(backup,'02:00:00:00:00:02',password));
await assert.rejects(openBackup(backup,mac,'wrong-test-password'));
backup[100]^=1;
await assert.rejects(openBackup(backup,mac,password));
const fake={mac:async()=>mac,write:async(at,b)=>flash.set(b,at),read:async(at,n)=>flash.slice(at,at+n)};
const noop=()=>{};
await assert.rejects(apply(fake,[[0,release.app]],mac,noop));
await assert.rejects(apply(fake,[[APP,release.app]],'wrong',noop));
const torn=flash.slice(); torn[APP]^=1; torn[TABLE]^=1;
const recovery=await rollbackPlan(torn,restored,release);
assert.deepEqual(recovery.map(([at])=>at),[APP,TABLE]);
const next=updatePlan({...state,current:false},release);
assert.deepEqual(next.map(([at])=>at),[APP]);
await assert.rejects(apply({...fake,read:async()=>new Uint8Array()},next,mac,noop));
console.log('PASS browser release, isolated UF2s, MAC-bound encrypted backup, recovery, verification and write bounds');

// Optional private rehearsal. Never persist the reconstructed flash or print its data.
if(process.env.LEGACY_APP && process.env.LEGACY_PREFIX){
  const old=new Uint8Array(SIZE).fill(255);
  old.set(bytes(process.env.LEGACY_PREFIX));
  old.set(bytes(process.env.LEGACY_APP),APP);
  old.set(randomBytes(65536),0xf00000);
  const legacy=await inspect(old,release);
  assert(legacy.legacy && !legacy.current);
  if(process.env.LEGACY_ADDR) assert(bytes(process.env.LEGACY_ADDR).every((v,i)=>v===legacy.id[8+i]));
  const plan=updatePlan(legacy,release);
  assert.deepEqual(plan.map(([at])=>at),[ID,TABLE,APP]);
  flash.set(old);
  await apply(fake,plan,mac,noop);
  const updated=await inspect(flash,release);
  assert(updated.current && updated.id.every((v,i)=>v===legacy.id[i]));
  for(const [a,b] of [[0,TABLE],[0x9000,APP],[ID+4096,SIZE]])
    assert(await sha(flash.subarray(a,b))===await sha(old.subarray(a,b)));
  flash[ID+4096]=0; // history written since migration
  flash[APP]^=1;
  await apply(fake,await rollbackPlan(flash,old,release),mac,noop);
  assert((await inspect(flash,release)).legacy);
  old[ID+4096]=0;
  await assert.rejects(inspect(old,release));
  console.log('PASS recognized legacy app, extracted addresses, migrated to public app, preserved non-target regions, rolled back after simulated interruption');
}
