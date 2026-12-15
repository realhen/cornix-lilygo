import {ESPLoader,Transport,ESPRESSIF_VID,USB_JTAG_SERIAL_PID} from 'esptool-js';
import {check,SIZE} from './core.mjs';

const filter = {usbVendorId:ESPRESSIF_VID, usbProductId:USB_JTAG_SERIAL_PID};

export async function connect() {
  const port=await navigator.serial.requestPort({filters:[filter]});
  const info=port.getInfo();
  check(info.usbVendorId===filter.usbVendorId && info.usbProductId===filter.usbProductId,
    'Select the ESP32-S3 USB JTAG/serial port.');
  const transport=new Transport(port,false);
  const silent={clean(){},write(){},writeLine(){}};
  const loader=new ESPLoader({transport,baudrate:115200,romBaudrate:115200,terminal:silent});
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
        // Bound esptool-js's incremental buffer copies. Its readFlash returns
        // before consuming the stub's final 16-byte SLIP digest.
        for (let i=0;i<length;i+=262144) {
          const n=Math.min(length-i,262144);
          const chunk=await loader.readFlash(at+i,n);
          check(chunk.length===n && (await transport.read(10000)).length===16,'Incomplete flash read.');
          bytes.set(chunk,i);
          onProgress((i+n)/length);
        }
        return bytes;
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
