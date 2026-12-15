// Keep esptool's real readFlash, SLIP decoder and acknowledgements. Only the
// port, chip setup and stub responses are simulated. No system port is opened.
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {ESPLoader} from 'esptool-js';
import {connect} from './serial.mjs';

const log=[],acks=[];
const cfg={vid:0x303a,chip:'ESP32-S3',size:'16MB',secure:false,crypt:0};
const device={
  getInfo:()=>({usbVendorId:cfg.vid,usbProductId:0x1001}),
  close:async()=>log.push('close'),
  writable:{getWriter:()=>({
    write:async data=>acks.push(Buffer.from(data).readUInt32LE(1)),
    releaseLock(){}
  })}
};
Object.defineProperty(globalThis,'navigator',{value:{serial:{requestPort:async opts=>{
  assert.deepEqual(opts.filters,[{usbVendorId:0x303a,usbProductId:0x1001}]);
  return device;
}}},configurable:true});

const flash=randomBytes(4096*10);
flash.fill(0xdb,4096,8192);
flash.fill(0xc0,8192,12288);
let fault='';
Object.assign(ESPLoader.prototype,{
  async detectChip(mode){
    assert.equal(mode,'no_reset');
    assert.equal(this.serialOptions.bufferSize,128*1024);
    this.chip={CHIP_NAME:cfg.chip,readMac:async()=>'02:00:00:00:00:01'};
  },
  async getSecurityInfo(){return {chipId:9,parsedFlags:{SECURE_BOOT_EN:cfg.secure},flashCryptCnt:cfg.crypt}},
  async runStub(){log.push('stub');this.IS_STUB=true},
  async detectFlashSize(){return cfg.size},
  async checkCommand(_,op,payload){
    assert.equal(op,0xd2);
    const params=Buffer.from(payload),at=params.readUInt32LE(),n=params.readUInt32LE(4);
    assert.equal(params.readUInt32LE(8),4096);
    log.push([at,n]);
    const data=flash.subarray(at,at+n),frames=[];
    for(let offset=0;offset<n;offset+=4096){
      frames.push(this.transport.slipWriter(data.subarray(offset,offset+(fault==='packet'?4095:4096))));
    }
    const digest=createHash('md5').update(data).digest();
    if(fault==='checksum')digest[0]^=1;
    frames.push(this.transport.slipWriter(fault==='short'?digest.subarray(0,10):digest));
    this.transport.buffer=new Uint8Array(Buffer.concat(frames));
    return 0;
  },
  async writeFlash(opts){log.push(opts)}
});
for(const [key,value] of [['vid',0],['chip','ESP32'],['secure',true],['crypt',1],['size','4MB']]){
  const orig=cfg[key];
  cfg[key]=value;
  log.length=0;
  await assert.rejects(connect());
  assert(log.every(v=>typeof v==='string'));
  if(key!=='size')assert(!log.includes('stub'));
  cfg[key]=orig;
}
const port=await connect();
log.length=0;
const progress=[];
const bytes=await port.read(4096,9*4096,n=>progress.push(n));
assert.deepEqual(Buffer.from(bytes),flash.subarray(4096));
assert.deepEqual(log,[[4096,16384],[20480,16384],[36864,4096]]);
assert.deepEqual(progress,Array.from({length:9},(_,i)=>(i+1)*4096));
assert.deepEqual(acks,[4096,8192,12288,16384,4096,8192,12288,16384,4096]);
for(fault of ['short','checksum','packet']){
  await assert.rejects(port.read(0,4096),fault==='packet'?/packet size/:/checksum mismatch/);
}
await port.write(65536,new Uint8Array(4096));
const last=log.at(-1);
assert(!last.eraseAll && last.compress && last.flashSize==='keep' && last.fileArray[0].address===65536);
await port.close();
console.log('PASS board guards, real SLIP reads, packet progress, acknowledgements, checksum failures and no mass erase');
