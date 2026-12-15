// Exercise the public artifacts, including fresh provisioning with no previous keyboard.
import assert from 'node:assert/strict';
import {readFileSync as read} from 'node:fs';
import {bundledImages} from './images.mjs';
import {newSet} from './new-set.mjs';
import {keyboardImage} from './keyboard.mjs';
import {sha} from './core.mjs';

const boot=read('dist/secure-templates/receiver/esp32-rmk-dongle.boot.bin');
const {manifest,image}=bundledImages('docs/update');
const catalog=JSON.parse(read('.upstream/catalog.json'));
const profiles=new Uint8Array(image('profiles'));
assert.deepEqual(manifest.keyboards.map(({name,label,id,keys})=>({name,label,id,keys})),catalog);
const seen=new Set();
for(const board of manifest.keyboards){
  const kit=await newSet(board.name,boot);
  const id=kit['0xe7f000.bin'];
  assert.equal(await sha(kit['0x10000.bin']),manifest.app.sha256);
  assert(!seen.has(await sha(id)));
  seen.add(await sha(id));
  for(const [side,name] of ['left','right'].entries()){
    const uf=kit[board.name+'-'+name+'.uf2'];
    const blocks=[];
    for(let at=0;at<uf.length;at+=512){
      const v=new DataView(uf.buffer,at,512);
      assert.equal(v.getUint32(12,true),0x1000+at/2);
      assert.equal(v.getUint32(28,true),0xada52840);
      blocks.push(uf.slice(at+32,at+288));
    }
    const app=Buffer.concat(blocks);
    assert(app.includes(id.slice(8,14)));
    assert(app.includes(id.slice(14+6*side,20+6*side)));
    assert(app.includes(id.slice(26+36*side,62+36*side)));
    assert(!app.includes(id.slice(46+36*(1-side),62+36*(1-side))));
  }
}
const lily=manifest.keyboards.find(b=>b.name==='lily58');
const id=(await newSet(lily.name,boot))['0xe7f000.bin'];
assert(!seen.has(await sha(id)));
profiles[lily.left.offset]^=1;
await assert.rejects(keyboardImage({},profiles,lily,id,0),/verification/);
await assert.rejects(newSet('unknown',boot),/supported profile/);
await assert.rejects(newSet('lily58',Buffer.alloc(boot.length)),/bootloader/);
console.log('PASS one receiver, '+seen.size+' keyboard profiles, both UF2s, isolated credentials and invalid inputs');
