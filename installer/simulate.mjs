// Feed the browser-generated provisioning bytes and UF2s to the three-device lab.
import {randomBytes} from 'node:crypto';
import {readFileSync as read,writeFileSync as write,mkdirSync,copyFileSync} from 'node:fs';
import {identity,halfImage,sha,SIZE,ID} from './core.mjs';

const lab=process.argv[2], source=lab+'/standard', dist=source+'/dist/secure-templates';
const output=lab+'/synthetic/bonds/release-browser';
mkdirSync(output,{recursive:true});
const addrs=randomBytes(18);
for (const i of [5,11,17]) addrs[i]|=192;
const id=identity(addrs,[0,1].map(i=>new Uint8Array([67,51,88,i,...randomBytes(32)])));
const flash=new Uint8Array(SIZE).fill(255);
flash.set(read(dist+'/receiver/esp32-rmk-dongle.inspect.bin'));
flash.set(id,ID);
write(lab+'/receiver.bin',flash);
copyFileSync(source+'/firmware/receiver/target/xtensa-esp32s3-none-elf/release/esp32-rmk-dongle',lab+'/receiver.elf');
const images=[];
for (const [side,name] of ['left','right'].entries()) {
  const file='cornix-'+name+'.uf2';
  const data=halfImage(new Uint8Array(read(dist+'/halves/cornix-'+name+'.bin')),id,side);
  write(output+'/'+file,data);
  images.push({file,size:data.length,sha256:await sha(data)});
}
write(output+'/release.json',JSON.stringify({images}));
