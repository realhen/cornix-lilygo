// Run from the project root. Evaluate the same preflight that the local page runs.
import {readFileSync} from 'node:fs';
import {strict as assert} from 'node:assert';
import {execFileSync} from 'node:child_process';
const html=readFileSync(new URL('esp32-rmk-dongle.html',import.meta.url),'utf8');
const code=html.slice(html.indexOf('const filenames='),html.indexOf('let fileRun='));
const {verifyRelease,checkUF2,checkApp,hexDigest,manifestEntries}=new Function(
  'requireValue',code+'; return {verifyRelease,checkUF2,checkApp,hexDigest,manifestEntries}'
)((ok,msg)=>{if(!ok)throw Error(msg)});
const paths=['dist/secure-templates/receiver/esp32-rmk-dongle.app.bin','dist/secure-templates/halves/cornix-left.uf2','dist/secure-templates/halves/cornix-right.uf2'];
const blanks=paths.map(path=>new Uint8Array(readFileSync(path)));
// Pipe ephemeral material between test processes only. No private release is loaded or written.
function fixture(){
  const pipe=execFileSync('python3',['-B','-c',`
import secrets, sys
sys.path.insert(0,'scripts')
from personalize_cornix import templates, personalize, ROOT
outputs=personalize(templates(ROOT / 'dist/secure-templates'), secrets.token_bytes(64))
for role in ('receiver','left','right'):
    sys.stdout.buffer.write(outputs[role][1])
`],{maxBuffer:8*1024*1024});
  let at=0;
  const result=blanks.map(b=>pipe.subarray(at,at+=b.length));
  assert.equal(at,pipe.length);
  return result;
}
const bytes=fixture();
const images=await Promise.all(paths.map(async(path,i)=>({
  role:['receiver','left','right'][i],file:path.split('/').at(-1),size:bytes[i].length,sha256:await hexDigest(bytes[i])
})));
const pack=items=>new File([JSON.stringify({format:'esp32-rmk-dongle-release-v1',images:items})],'release.json');
const files=images.map(({file},i)=>new File([bytes[i]],file));
assert.equal((await verifyRelease(pack(images),files)).length,4);
for(let i=0;i<3;i++){
  const blank={...images[i],sha256:await hexDigest(blanks[i])};
  await assert.rejects(verifyRelease(pack([blank]),[new File([blanks[i]],blank.file)]),/Blank template/);
}
const other=fixture()[1];
const mixed=[images[0],{...images[1],sha256:await hexDigest(other)},images[2]];
await assert.rejects(verifyRelease(pack(mixed),[files[0],new File([other],mixed[1].file),files[2]]),/different sets/);
const swapped={...images[1],size:bytes[2].length,sha256:images[2].sha256};
await assert.rejects(verifyRelease(pack([swapped]),[new File([bytes[2]],swapped.file)]),/incorrect half/);

assert.equal((await verifyRelease(pack(images.slice(0,1)),files.slice(0,1))).length,2);
const [a,l,r]=images;
for(const items of [[],[a,a],[a,{...l,sha256:a.sha256}],[{...r,file:l.file}],[{...a,size:0x300001}],[{...a,sha256:'x'}],[{...a,file:'../'+a.file}],[{...l,role:'constructor'}]]){
  assert.throws(()=>manifestEntries({format:'esp32-rmk-dongle-release-v1',images:items}));
}
await assert.rejects(verifyRelease(pack(images),[files[0],files[1],files[1]]),/exactly once/);
await assert.rejects(verifyRelease(pack([a]),files),/exactly once/);
await assert.rejects(verifyRelease(pack([{...a,sha256:'a'.repeat(64)}]),files.slice(0,1)),/SHA-256 mismatch/);
await assert.rejects(verifyRelease(pack([{...a,size:a.size-1}]),files.slice(0,1)),/Size mismatch/);
for(const i of [0,4,8,12,16,20,24,28,32+3,36,288,508,512+12,bytes[1].length-1]){
  const bad=Uint8Array.from(bytes[1]);bad[i]^=1;
  assert.throws(()=>checkUF2(bad),/UF2/,'UF2 byte '+i);
}
assert.throws(()=>checkUF2(bytes[1].slice(0,-1)));
for(const i of [0,1,2,3,6,12,23,24,28,32,80,bytes[0].length-33,bytes[0].length-1]){
  const bad=Uint8Array.from(bytes[0]);bad[i]^=1;
  await assert.rejects(checkApp(bad));
}
for(const suffix of ['esp32-rmk-dongle.inspect.bin','usb_probe.app.bin','esp32-rmk-dongle.table.bin']){
  await assert.rejects(checkApp(new Uint8Array(readFileSync('dist/secure-templates/receiver/'+suffix))));
}
await assert.rejects(checkApp(new Uint8Array([...bytes[0],255])));
await assert.rejects(checkApp(bytes[0].subarray(0,1800)));
console.log('PASS · ephemeral receiver app and UF2s, blank, mixed and swapped sets, manifest and corruption cases, merged image, probe and table rejection');
