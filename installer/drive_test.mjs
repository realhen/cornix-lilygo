import assert from 'node:assert/strict';
import {ascii,halfImage,identity} from './core.mjs';
import {flashHalf} from './drive.mjs';
import {info,readback} from './drive_fixture.mjs';

const addresses=crypto.getRandomValues(new Uint8Array(18));
for(const i of [5,11,17])addresses[i]|=192;
const id=identity(addresses,[0,1].map(i=>new Uint8Array([67,51,88,i,...crypto.getRandomValues(new Uint8Array(32))])));
const template=new Uint8Array(1024);
template.set(ascii('CNX-LTK-NRF-V01!'),240); // record starts in the next UF2 block
template.set(ascii('CNX-ADDRESS-V01!'),620);
const release={left:template,right:template.slice()};
release.right[70]=1;

function fixture(side=0) {
  const image=halfImage(release[side?'right':'left'],id,side);
  const current=readback(image);
  current[32]^=1;
  const state={info,current,checks:0,reads:0,creates:0,writes:0,closes:0,aborts:0,started:0};
  const dir={name:'cornix',async getFileHandle(name,opts) {
    if(name==='INFO_UF2.TXT')return {getFile:()=>new Blob([state.info])};
    if(name==='CURRENT.UF2'){
      state.reads++;
      return {getFile:()=>new Blob([state.current])};
    }
    assert.match(name,side?/^R[A-F0-9]{7}\.UF2$/:/^L[A-F0-9]{7}\.UF2$/);
    if(!opts?.create){
      if(state.collision)return {};
      throw new DOMException('Absent','NotFoundError');
    }
    state.creates++;
    return {async createWritable(){
      if(state.fail==='open')throw new DOMException('Denied','NotAllowedError');
      return {
        async write(bytes) {
          state.writes++;
          assert.deepEqual(bytes,image);
          if(state.fail==='write')throw new Error('Ejected');
        },
        async close(){
          state.closes++;
          if(state.fail==='close')throw new Error('Ejected');
        },
        async abort(){state.aborts++}
      };
    }};
  }};
  const opts={dir,release,id,side,verifyReceiver:async()=>{state.checks++;},
    approve:()=>true,started:()=>{state.started++;}};
  return {state,opts,image};
}
for (const side of [0,1]) {
  const {state,opts,image}=fixture(side);
  assert.equal(await flashHalf(opts),'sent');
  assert.deepEqual([state.reads,state.checks,state.creates,state.writes,state.closes],[2,2,1,1,1]);
  state.current=readback(image);
  opts.approve=()=>assert.fail('Unnecessary write confirmation');
  assert.equal(await flashHalf(opts),'verified');
  assert.equal(state.writes,1);
}
for(const change of [
  ({opts})=>opts.side=1,
  ({state})=>state.info=info.replace('Board-ID: cornix','Board-ID: unknown'),
  ({state})=>state.info=info.replace('not found','present'),
  ({state})=>state.current=state.current.slice(0,-512),
  ({state})=>state.current[12]^=1,
  ({state})=>state.current[512+28]^=1,
  ({state})=>state.current[512+32+20]^=1,
  ({state})=>state.collision=true,
  ({state,opts})=>opts.approve=()=>{state.current[100]^=1;return true;},
  ({state,opts})=>opts.verifyReceiver=async()=>{if(++state.checks===2)throw Error('receiver changed');}
]){
  const f=fixture();
  change(f);
  await assert.rejects(flashHalf(f.opts));
  assert.equal(f.state.creates,0);
}
{
  const {opts,state}=fixture();
  opts.approve=()=>false;
  assert.equal(await flashHalf(opts),'cancelled');
  assert.equal(state.creates,0);
  opts.approve=()=>true;
  state.fail='open';
  await assert.rejects(flashHalf(opts));
  assert.equal(state.writes,0);
}
for(const fail of ['write','close']){
  const {opts,state}=fixture(1);
  state.fail=fail;
  assert.equal(await flashHalf(opts),'uncertain');
  assert.deepEqual([state.started,state.writes,state.aborts],[1,1,1]);
}
console.log('PASS both drives, exact UF2 payloads, no-op, wrong side/key, corrupt readback, changed drive/receiver, refusal and ejection');
