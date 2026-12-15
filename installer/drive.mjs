// The Cornix bootloader reports a board ID, but not a side. Identify the half
// from its installed provisioning record, never from the volume name alone.
import {ascii,check,equal,halfImage,slot} from './core.mjs';

const BLOCK=512, PAYLOAD=256, START=0x1000, LIMIT=0x90000;
const CURRENT_BLOCKS=0xe90, READ_FAMILY=0x239a0029, WRITE_FAMILY=0xada52840;

async function readFile(dir,name,size) {
  const file=await (await dir.getFileHandle(name)).getFile();
  check(size ? file.size===size : file.size>0 && file.size<=4096,'Unexpected '+name+' size.');
  const data=new Uint8Array(await file.arrayBuffer());
  check(data.length===file.size,'Incomplete drive read.');
  return data;
}

async function readDrive(dir) {
  const info=new TextDecoder().decode(await readFile(dir,'INFO_UF2.TXT')).replaceAll('\r','');
  check(/^UF2 Bootloader /m.test(info) && /^Board-ID: cornix$/m.test(info) &&
    /^Model: cornix$/m.test(info) && /^SoftDevice: not found$/m.test(info),
    'Select the root of the standard Cornix boot drive.');
  return readFile(dir,'CURRENT.UF2',CURRENT_BLOCKS*BLOCK);
}

function unpack(uf,family) {
  const count=uf.length/BLOCK;
  check(Number.isInteger(count) && count>0 &&
    (family===READ_FAMILY ? count===CURRENT_BLOCKS : START+count*PAYLOAD<=LIMIT),
    'Unexpected Cornix image size.');
  const data=new Uint8Array(count*PAYLOAD);
  const v=new DataView(uf.buffer,uf.byteOffset,uf.byteLength);
  for(let i=0;i<count;i++) {
    const p=i*BLOCK;
    const header=[0x0a324655,0x9e5d5157,0x2000,START+i*PAYLOAD,PAYLOAD,i,count,family];
    check(header.every((x,j)=>v.getUint32(p+4*j,true)===x) && v.getUint32(p+508,true)===0x0ab16f30,
      'Invalid Cornix UF2 block or address range.');
    data.set(uf.subarray(p+32,p+32+PAYLOAD),i*PAYLOAD);
  }
  return data;
}

export function inspectHalf(current,candidate,id,side) {
  const target=unpack(candidate,WRITE_FAMILY);
  const installed=unpack(current,READ_FAMILY).subarray(0,LIMIT-START);
  const expected=id.subarray(26+36*side,62+36*side);
  const marker='CNX-LTK-NRF-V01!';
  const at=slot(target,marker);
  check(equal(target.subarray(at,at+36),expected),'Incorrect update image.');
  // A shorter update can leave stale bytes beyond the new application.
  // Compare the programmed range before searching for older bond slots.
  if(equal(installed.subarray(0,target.length),target))return true;
  const pos=slot(installed,marker);
  check(equal(installed.subarray(pos,pos+3),ascii('C3X')),'Unknown half firmware.');
  check(installed[pos+3]===side,'Wrong half. Select the '+(side?'right':'left')+' Cornix drive.');
  check(equal(installed.subarray(pos,pos+36),expected),'This half does not match the connected receiver.');
  return false;
}

export async function flashHalf({dir,release,id,side,verifyReceiver,approve,started}) {
  check(side===0 || side===1,'Invalid keyboard side.');
  const name=side?'right':'left';
  await verifyReceiver();
  const candidate=halfImage(release[name],id,side);
  const first=await readDrive(dir);
  if(inspectHalf(first,candidate,id,side))return 'verified';
  if(!approve(dir.name))return 'cancelled';

  // Use a fresh 8.3 filename and refuse to replace an existing file.
  const suffix=crypto.getRandomValues(new Uint32Array(1))[0].toString(16).padStart(8,'0').slice(1);
  const filename=(side?'R':'L')+suffix.toUpperCase()+'.UF2';
  try {
    await dir.getFileHandle(filename);
    throw new Error('Output filename already exists. Reconnect the drive.');
  } catch(error) {
    if(error.name!=='NotFoundError')throw error;
  }
  check(equal(first,await readDrive(dir)),'Drive changed during confirmation. Start again.');
  await verifyReceiver();
  const file=await dir.getFileHandle(filename,{create:true});
  const stream=await file.createWritable();
  // A UF2 bootloader can consume blocks and reset during write or close.
  // Never retry automatically or call a disconnect proof of installation.
  started();
  try {
    await stream.write(candidate);
    await stream.close();
  } catch {
    try {await stream.abort();} catch {}
    return 'uncertain';
  }
  return 'sent';
}
