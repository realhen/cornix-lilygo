// Only public, unprovisioned images from a clean browser build may enter Pages.
import {readFileSync as read,writeFileSync as write,mkdirSync,existsSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {bundledImages} from './images.mjs';
import {build} from 'esbuild';
import {check,espSize,sha} from './core.mjs';
import {fileURLToPath} from 'node:url';

process.chdir(fileURLToPath(new URL('.',import.meta.url)));
const pages='../docs/update', dist='../dist/secure-templates';
const version=read('VERSION','utf8').trim();
const halfVersion=read('HALF_VERSION','utf8').trim();
const output='../dist/browser/v'+version;
const files={
  app:read(dist+'/receiver/esp32-rmk-dongle.app.bin'),
  table:read(dist+'/receiver/esp32-rmk-dongle.table.bin'),
  left:read(dist+'/halves/cornix-left.bin'),
  right:read(dist+'/halves/cornix-right.bin')
};
let previousProfiles;
if(existsSync(pages+'/manifest.json')) {
  const {manifest:prior,image}=bundledImages(pages);
  // The first release used one version for all three devices.
  if((prior.halfVersion??prior.version)===halfVersion) {
    files.left=image('left');
    files.right=image('right');
    if(prior.profiles)previousProfiles={catalog:prior.keyboards,bytes:image('profiles')};
    console.log('Reusing published half templates v'+halfVersion);
  }
  if(prior.version!==version) {
    mkdirSync('../dist/browser',{recursive:true});
    write('../dist/browser/previous.app.bin',image('app'));
    write('../dist/browser/previous.table.bin',image('table'));
  }
}
const keyboards=JSON.parse(read('../.upstream/catalog.json'));
const parts=[];
let offset=0;
for(const board of keyboards) {
  if(board.name==='cornix')continue; // Kept as individual images for the verified drive writer.
  for(const side of ['left','right']) {
    const previous=previousProfiles?.catalog.find(b=>b.name===board.name)?.[side];
    const part=previous?previousProfiles.bytes.subarray(previous.offset,previous.offset+previous.size):
      read(dist+'/profiles/'+board.name+'/'+side+'.bin');
    board[side]={offset,size:part.length,sha256:await sha(part)};
    parts.push(part);
    offset+=part.length;
  }
  check(!parts.at(-1).equals(parts.at(-2)),'Identical side templates for '+board.name);
}
files.profiles=Buffer.concat(parts);
if(previousProfiles)check(JSON.stringify(keyboards)===JSON.stringify(previousProfiles.catalog),
  'Bump HALF_VERSION before changing the published profile catalog.');
for (const file of Object.values(files)) {
  check(!file.includes('/Users/') && !file.includes('/home/'),'Rebuild with path remapping');
}
check([version,halfVersion].every(v=>/^\d+\.\d+\.\d+$/.test(v)),'Invalid version');
check(files.app.includes('realhen') && files.app.includes('ESP32 RMK Dongle'),'Unexpected USB identity');
check(await espSize(files.app)===files.app.length && files.app.includes('CNX-ID01') &&
  !files.app.includes("CNX-LTK-RX"),
  'Refusing embedded receiver credentials or non-browser app');
check(files.table.length===3072 && files.table.includes('identity\0') &&
  files.table.readUInt32LE(100)===0x310000 && files.table.readUInt32LE(132)===0x610000 &&
  files.table.readUInt32LE(164)===0x910000 && files.table.readUInt32LE(196)===0xe7f000 &&
  files.table.readUInt32LE(200)===4096,'Incorrect partition map');
for (const side of [files.left,files.right,...parts]) {
  for (const [tag,length] of [['CNX-ADDRESS-V01!',12],['CNX-LTK-NRF-V01!',36]]) {
    const index=side.indexOf(tag);
    check(index>=0 && index===side.lastIndexOf(tag) &&
      side.subarray(index+16,index+16+length).equals(Buffer.alloc(length)),'Unsafe half image');
  }
}
check(!files.left.equals(files.right),'Identical side templates');
const manifest={version,halfVersion,keyboards};
for(const [name,bytes] of Object.entries(files)) manifest[name]={size:bytes.length,sha256:await sha(bytes)};
const versions=existsSync(pages+'/versions.json')?JSON.parse(read(pages+'/versions.json')):{};
if(versions[version])check(versions[version]===manifest.app.sha256,'Bump VERSION before changing a published app.');
versions[version]=manifest.app.sha256;
manifest.known=Object.values(versions);
const result=await build({absWorkingDir:process.cwd(),entryPoints:['ui.mjs'],bundle:true,platform:'browser',minify:true,write:false,
  legalComments:'inline',plugins:[{name:'verified-images',setup(b){
    b.onResolve({filter:/^\.\/(release\.json|\w+\.img)$/},args=>({path:args.path.slice(2),namespace:'firmware'}));
    b.onLoad({filter:/.*/,namespace:'firmware'},args=>args.path==='release.json'?
      {contents:JSON.stringify(manifest),loader:'json'}:{contents:files[args.path.split('.')[0]],loader:'binary'});
  }}]});
const bundle=result.outputFiles[0].contents;
const hash=createHash('sha256').update(bundle).digest('base64');
const script='installer.js';
const html=read('index.html','utf8').replaceAll('@HASH@',hash).replace('@SCRIPT@',script);
const notices=['@noble/hashes/LICENSE','esptool-js/LICENSE','pako/LICENSE','atob-lite/LICENSE.md']
  .map(path=>path+'\n\n'+read('node_modules/'+path,'utf8'))
  .concat('ZMK keyboard profiles\n\n'+read('../tools/dongle/keyboard_profiles/ZMK-LICENSE','utf8')).join('\n\n');
for (const dir of [pages,output]) {
  mkdirSync(dir,{recursive:true});
  write(dir+'/'+script,bundle);
  write(dir+'/index.html',html);
  write(dir+'/LICENSES.txt',notices);
  write(dir+'/versions.json',JSON.stringify(versions,null,2)+'\n');
  write(dir+'/manifest.json',JSON.stringify(manifest,null,2)+'\n');
}
write(output+'/SHA256SUMS',(await Promise.all([script,'index.html','manifest.json','versions.json','LICENSES.txt']
  .map(async name=>await sha(read(output+'/'+name))+'  '+name))).join('\n')+'\n');
console.log('Built public installer v'+version+' with no owner files.');
