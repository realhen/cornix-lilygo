import {ESPLoader,Transport,ESPRESSIF_VID,USB_JTAG_SERIAL_PID} from 'esptool-js';
import {md5} from '@noble/hashes/legacy';
import {check,equal,SIZE} from './core.mjs';

const filter = {usbVendorId:ESPRESSIF_VID, usbProductId:USB_JTAG_SERIAL_PID};

// The stub can push a whole request before waiting for acknowledgements.
// Even with worst-case SLIP escaping, four 4 KiB packets fit in this buffer.
const PACKET=4096, BLOCK=4*PACKET;
class ReceiverTransport extends Transport {
  read(timeout) {
    // Limit idle waits during flash reads only. Erase/write deadlines are separate.
    return super.read(this.reading?Math.min(timeout,15000):timeout);
  }
}

export async function connect() {
  const port=await navigator.serial.requestPort({filters:[filter]});
  const info=port.getInfo();
  check(info.usbVendorId===filter.usbVendorId && info.usbProductId===filter.usbProductId,
    'Select the ESP32-S3 USB JTAG/serial port.');
  const transport=new ReceiverTransport(port,false);
  const silent={clean(){},write(){},writeLine(){}};
  const loader=new ESPLoader({transport,baudrate:115200,romBaudrate:115200,terminal:silent,
    serialOptions:{bufferSize:128*1024}});
  const close=()=>transport.disconnect().catch(()=>{});
  try {
    await loader.detectChip('no_reset');
    check(loader.chip.CHIP_NAME==='ESP32-S3','Incorrect chip. Expected ESP32-S3.');
    const sec=await loader.getSecurityInfo();
    check(sec.chipId===9 && !sec.parsedFlags.SECURE_BOOT_EN &&
      !sec.parsedFlags.SECURE_DOWNLOAD_ENABLE && sec.flashCryptCnt===0,
      'Unsupported chip security configuration. No writes allowed.');
    const mac=async()=> (await loader.chip.readMac(loader)).toLowerCase();
    const first=await mac();
    check(/^([0-9a-f]{2}:){5}[0-9a-f]{2}$/.test(first) &&
      first!=='00:00:00:00:00:00' && first!=='ff:ff:ff:ff:ff:ff','Invalid MAC address.');
    await loader.chip.postConnect?.(loader);
    await loader.runStub();
    check(loader.IS_STUB && await loader.detectFlashSize()==='16MB' && await mac()===first,
      'Expected a stable 16 MiB LilyGO connection.');
    return {
      device:port,mac,close,
      async read(at,length,onProgress=()=>{}) {
        check(at>=0 && length>0 && at+length<=SIZE && length%4096===0,'Invalid read range.');
        const bytes=new Uint8Array(length);
        transport.reading=true;
        try {
          for(let i=0;i<length;i+=BLOCK) {
            const n=Math.min(length-i,BLOCK);
            let received=0;
            const chunk=await loader.readFlash(at+i,n,(packet,count)=>{
              received+=packet.length;
              check(packet.length===PACKET && count===received && count<=n,'Invalid USB packet size.');
              onProgress(i+received);
            });
            check(received===n && chunk.length===n,'Incomplete flash read.');
            // The stub sends an MD5 packet after the data. This checks transfer
            // errors only. Release trust still comes from the SHA-256 allowlist.
            const digest=await transport.read(10000);
            check(digest.length===16 && equal(md5(chunk),digest),'USB block checksum mismatch.');
            bytes.set(chunk,i);
          }
          return bytes;
        } finally {
          transport.reading=false;
        }
      },
      async write(address,data) {
        await loader.writeFlash({fileArray:[{address,data}],flashSize:'keep',flashMode:'keep',
          flashFreq:'keep',eraseAll:false,compress:true});
      }
    };
  } catch (error) {
    await close();
    throw error;
  }
}
