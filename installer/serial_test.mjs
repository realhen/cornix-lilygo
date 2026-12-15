// Simulate Web Serial and the esptool boundary without requesting a system port.
import {build} from 'esbuild';
import assert from 'node:assert/strict';
import vm from 'node:vm';
const ctx={
  Uint8Array,log:[],vid:0x303a,chip:'ESP32-S3',size:'16MB',secure:false,crypt:0,short:false,
  navigator:{serial:{requestPort:async opts=>{
    assert.equal(opts.filters[0].usbVendorId,0x303a);
    assert.equal(opts.filters[0].usbProductId,0x1001);
    return {getInfo:()=>({usbVendorId:ctx.vid,usbProductId:0x1001})};
  }}}
};
const fake=`
export const ESPRESSIF_VID=0x303a,USB_JTAG_SERIAL_PID=0x1001;
export class Transport {
  async disconnect(){log.push('close')}
  async read(){return new Uint8Array(short?10:16)}
}
export class ESPLoader {
  chip={CHIP_NAME:chip,readMac:async()=>'02:00:00:00:00:01'};
  async detectChip(mode){log.push(mode)}
  async getSecurityInfo(){return {chipId:9,parsedFlags:{SECURE_BOOT_EN:secure},flashCryptCnt:crypt}}
  async runStub(){log.push('stub');this.IS_STUB=true}
  async detectFlashSize(){return size}
  async readFlash(at,n){log.push([at,n]);return new Uint8Array(n)}
  async writeFlash(opts){log.push(opts)}
}`;
const bundle=await build({entryPoints:['installer/serial.mjs'],format:'iife',globalName:'serial',bundle:true,write:false,
  plugins:[{name:'test',setup(b){
    b.onResolve({filter:/^esptool-js$/},()=>({path:'esptool',namespace:'mock'}));
    b.onLoad({filter:/.*/,namespace:'mock'},()=>({contents:fake}));
  }}]});
vm.runInNewContext(bundle.outputFiles[0].text,ctx);
for(const [key,value] of [['vid',0],['chip','ESP32'],['secure',true],['crypt',1],['size','4MB']]){
  const orig=ctx[key];
  ctx[key]=value;
  ctx.log.length=0;
  await assert.rejects(ctx.serial.connect());
  assert(ctx.log.every(v=>typeof v==='string'));
  if(key!=='size')assert(!ctx.log.includes('stub'));
  ctx[key]=orig;
}
const port=await ctx.serial.connect();
ctx.log.length=0;
await port.read(0,524288);
assert.equal(JSON.stringify(ctx.log),'[[0,262144],[262144,262144]]');
ctx.short=true;
await assert.rejects(port.read(0,4096));
await port.write(65536,new Uint8Array(4096));
const last=ctx.log.at(-1);
assert(!last.eraseAll && last.compress && last.flashSize==='keep' && last.fileArray[0].address===65536);
await port.close();
console.log('PASS serial filters, wrong board, secure boot, flash encryption, flash size, chunking and no mass erase');
