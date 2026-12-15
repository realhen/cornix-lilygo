// This runs in a disposable simulator lab. No serial port or production credentials.
import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {APP,META,SIZE,SLOTS,TABLE,espSize,selection,sha} from '../../installer/core.mjs';
import {checkQuick} from '../../installer/quick.mjs';

const flash=new Uint8Array(readFileSync('receiver.bin'));
assert.equal(flash.length,SIZE);
const app=flash.slice(APP,APP+await espSize(flash.subarray(APP)));
const table=flash.slice(TABLE,TABLE+3072);
// Give the simulated prior image a different version byte and valid trailer.
// Its hash is accepted only by this test's in-memory release.
const old=app.slice();
old[48]^=1;
old[old.length-33]^=1;
old.set(createHash('sha256').update(old.subarray(0,-32)).digest(),old.length-32);
assert.equal(await espSize(old),old.length);
flash.set(old,SLOTS[0]);
flash.set(selection(1,2),META);
const before=flash.slice();
const writes=[];
const device={
  mac:async()=>'02:00:00:00:00:01',
  async write(at,data){writes.push(at);flash.set(data,at);}
};
const release={app,table,known:[await sha(old),await sha(app)]};
const session=await checkQuick(device,await device.mac(),release,async(_,at,n)=>flash.slice(at,at+n));
await session.install(()=>{});
assert.deepEqual(writes,[SLOTS[1],META+4096]);
assert.deepEqual(flash.subarray(0,SLOTS[1]),before.subarray(0,SLOTS[1]));
assert.deepEqual(flash.subarray(META+8192),before.subarray(META+8192));
assert.deepEqual(flash.slice(META+4096,META+8192),selection(2));
writeFileSync(process.argv[2],flash,{flag:'wx',mode:0o600});
