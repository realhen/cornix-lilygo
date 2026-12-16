// Offline provisioning for a NEW set only. No serial port or USB access.
import {existsSync,mkdirSync,readFileSync,realpathSync,writeFileSync} from 'node:fs';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomBytes} from 'node:crypto';
import {bundledImages} from './images.mjs';
import {APP,ID,SIZE,TABLE,check,identity,inspect,verifyRelease,sha} from './core.mjs';
import {keyboardImage} from './keyboard.mjs';

const pages=fileURLToPath(new URL('../docs/update/',import.meta.url));

export async function newSet(model,boot) {
  const {manifest,image}=bundledImages(pages);
  const board=manifest.keyboards.find(b=>b.name===model);
  check(board,'Choose a supported profile: '+manifest.keyboards.map(b=>b.name).join(', '));
  const files=Object.fromEntries(['app','table','left','right'].map(k=>[k,new Uint8Array(image(k))]));
  const release=await verifyRelease(files,manifest);
  release.known=manifest.known;
  const profiles=new Uint8Array(image('profiles'));
  const addresses=randomBytes(18);
  for(const i of [5,11,17])addresses[i]|=192;
  const id=identity(addresses,[0,1].map(side=>new Uint8Array([67,51,88,side,...randomBytes(32)])));
  const flash=new Uint8Array(SIZE).fill(255);
  check(boot.length===15104,'Unexpected bootloader size.');
  const output={};
  for(const [offset,bytes] of [[0,boot],[TABLE,files.table],[APP,files.app],[ID,id]]){
    flash.set(bytes,offset);
    output['0x'+offset.toString(16)+'.bin']=bytes;
  }
  // Applies the same bootloader digest, partition, identity and app checks as the updater.
  check((await inspect(flash,release)).current,'Unrecognized initial image.');
  for(const [side,name] of ['left','right'].entries()){
    output[model+'-'+name+'.uf2']=await keyboardImage(release,profiles,board,id,side);
  }
  return output;
}

if(process.argv[1] && realpathSync(process.argv[1])===fileURLToPath(import.meta.url)){
  const [model,boot,out]=process.argv.slice(2);
  check(process.argv.length===5,'Usage: node installer/new-set.mjs MODEL BOOTLOADER NEW_PRIVATE_DIRECTORY');
  const dir=resolve(out);
  check(realpathSync(dirname(dir))===dirname(dir),'Use the real parent path.');
  for(let p=dirname(dir);;p=dirname(p)){
    check(!existsSync(join(p,'.git')),'Keep the set outside Git.');
    if(p===dirname(p))break;
  }
  const files=await newSet(model,readFileSync(boot));
  mkdirSync(dir,{mode:0o700});
  const sums=[];
  for(const [name,data] of Object.entries(files)){
    writeFileSync(join(dir,name),data,{flag:'wx',mode:0o600});
    sums.push(await sha(data)+'  '+name);
  }
  writeFileSync(join(dir,'SHA256SUMS'),sums.join('\n')+'\n',{flag:'wx',mode:0o600});
  console.log('Created a private '+model+' set. Back up the whole directory. No devices were accessed.');
}
