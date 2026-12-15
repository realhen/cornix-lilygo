// Build a disposable CURRENT.UF2 in the format reported by the Cornix bootloader.
// The boot drive uses a different family ID and spans more than the application.
export const info='UF2 Bootloader test\r\nModel: cornix\r\nBoard-ID: cornix\r\nSoftDevice: not found\r\n';
export function readback(candidate) {
  const count=0xe90, bytes=new Uint8Array(count*512);
  const view=new DataView(bytes.buffer);
  for(let i=0;i<count;i++) {
    const p=512*i;
    [0x0a324655,0x9e5d5157,0x2000,4096+256*i,256,i,count,0x239a0029]
      .forEach((v,j)=>view.setUint32(p+j*4,v,true));
    if(p<candidate.length)bytes.set(candidate.subarray(p+32,p+288),p+32);
    else bytes.fill(255,p+32,p+288);
    view.setUint32(p+508,0x0ab16f30,true);
  }
  return bytes;
}
