// Run after the sleep simulator build. Use the same JavaScript as the local dashboard.
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import assert from 'node:assert/strict';
const html = readFileSync(new URL('esp32-rmk-dongle.html', import.meta.url), 'utf8');
function section(start, stop) {
  const a = html.indexOf(start), b = html.indexOf(stop, a);
  assert(a >= 0 && b > a);
  return html.slice(a,b);
}
const { savePacket, request, decode, profilePacket, defaultConfig, crc16 } = new Function(
  section('function requireValue(', 'function wakeEvidence(') +
  section('function savePacket(', "$('save').onclick") +
  '; return {savePacket,request,decode,profilePacket,defaultConfig,crc16}'
)();
const get = request('S');
const cases = [[get,5]];
for (let minutes=1;minutes<=60;minutes++) {
  cases.push([savePacket(minutes),minutes], [get,minutes]);
}
for (let i=6;i<32;i++) {
  const bad = savePacket(5);
  bad[i] ^= 1;
  cases.push([bad,null], [get,60]);
}
cases.push([savePacket(5),5],[get,5]);
const bytes = execFileSync(process.argv[2], ['--timer-packets'], {
  input: Buffer.concat(cases.map(([pkt])=>pkt))
});
assert.equal(bytes.length,32*cases.length);
for (const [i,[pkt,expected]] of cases.entries()) {
  const reply = new DataView(bytes.buffer,bytes.byteOffset+32*i,32);
  const read = ()=>decode('S',reply,pkt);
  if (expected===null) assert.throws(read,/Invalid timer command/);
  else {
    const parsed=read();
    assert.equal(parsed.policy,3);
    assert.equal(parsed.minutes,expected);
    assert.equal(parsed.remaining,expected*60);
    assert.equal(parsed.sleep,0);
  }
}
console.log('PASS · '+cases.length+' dashboard packets through the Rust timer with mock flash, all minute values and corrupted writes');

// Exercise the same browser frames against the real receiver settings task.
const custom={mode:2,timers:[5,30,9],custom:[[20,50,4],[20,259,11]]};
let previous=defaultConfig();
const frames=[];
function valid(c){
  frames.push([profilePacket(c,previous),c],[get,c]); previous=c;
}
function reject(p){frames.push([p,null],[get,previous])}
valid(custom);
valid({...custom,mode:1});
valid({...custom,mode:0});
reject(profilePacket(custom,defaultConfig())); // should conflict with saved custom and timers
const good=profilePacket(custom,previous);
for(let i=6;i<32;i++){
  const bad=good.slice();bad[i]^=1;reject(bad);
}
// Check the receiver enforces limits even with a valid checksum.
for(const [i,x] of [[2,3],[3,0],[4,61],[5,0],[6,10],[6,16],[6,35],[9,2],[9,13],[10,205],[10,25],[11,4],[12,2],[13,10]]){
  const bad=good.slice();bad[10+i]=x;
  const crc=crc16(bad.slice(10,24));
  bad.set([crc&255,crc>>8],24);reject(bad);
}
for(const ms of [15,20,25,30]){
  for(let sec=2;sec<=12;sec++){
    const skip=Math.floor(Math.min(5200,sec*500-1)/ms)-1;
    valid({...custom,custom:[[ms,skip,sec],[200,25,11]]});
  }
}
valid(defaultConfig());
const outputs=execFileSync(process.argv[2],['--timer-packets'],{input:Buffer.concat(frames.map(([p])=>p))});
assert.equal(outputs.length,32*frames.length);
for(const [idx,[p,c]] of frames.entries()){
  const view=new DataView(outputs.buffer,outputs.byteOffset+idx*32,32);
  const parse=()=>decode('S',view,p);
  if(!c)assert.throws(parse,/Invalid timer command|Another dashboard/);
  else assert.deepEqual(parse().config,c);
}
console.log('PASS · '+frames.length+' profile packets through Rust including conflicts, forged checksums and boundary values');
