// This module has no device, DOM or network access. Byte offsets are absolute.
export const SIZE = 0x1000000, APP = 0x10000, TABLE = 0x8000, ID = 0xe7f000;
const SECTOR = 4096, HISTORY = 0xe80000, STORE = 0xf00000;
const BOOT_SHA = '2a71d69b471e20c2bac7fb469f3c6a807b3ebee780e348e5889db0da849ca363';
const OLD_TABLE = '4343e27db1e5c77da9acdae36fb9422abf8611e1f7fec0b23bf228d2601c1ed8';
const OLD_APP = '816d2a3add28d3ff42276e7620a277487e60d82d16ed92ec29d6cace4dd86a4f';
export const ascii = text => new TextEncoder().encode(text);
export const equal = (a,b) => a.length === b.length && a.every((v,i) => v === b[i]);
const erased = a => a.every(x=>x===255);
const digest = async a => new Uint8Array(await crypto.subtle.digest('SHA-256',a));
export const sha = async a => Array.from(await digest(a),v=>v.toString(16).padStart(2,'0')).join('');
const view = b => new DataView(b.buffer,b.byteOffset,b.length);
const align = n => Math.ceil(n/SECTOR)*SECTOR;
export function check(ok, message) {
  if (!ok) throw new Error(message);
}

export function slot(bytes, marker) {
  const tag = ascii(marker);
  let pos = -1;
  for (let i=bytes.indexOf(tag[0]);i!==-1;i=bytes.indexOf(tag[0],i+1)) {
    if (equal(bytes.subarray(i,i+tag.length),tag)) {
      check(pos<0,'Duplicate provisioning slot.');
      pos=i+tag.length;
    }
  }
  check(pos>0,'Missing provisioning slot.');
  return pos;
}

function crc(bytes) {
  let c = -1;
  for (const v of bytes) {
    c ^= v;
    for (let j=0;j<8;j++) c = (c>>>1) ^ ((c&1) ? 0xedb88320 : 0);
  }
  return ~c >>> 0;
}

export function identity(addresses, records) {
  const bytes = new Uint8Array(SECTOR).fill(255);
  bytes.set(ascii('CNX-ID01'));
  bytes.set(addresses,8);
  records.forEach((r,i)=>bytes.set(r,26+i*36));
  view(bytes).setUint32(98,crc(bytes.subarray(0,98)),true);
  validateIdentity(bytes);
  return bytes;
}

function validateIdentity(b) {
  const error = 'Invalid receiver identity. Use the saved recovery file.';
  check(b.length===SECTOR && equal(b.slice(0,8),ascii('CNX-ID01')) &&
    crc(b.subarray(0,98))===view(b).getUint32(98,true) && erased(b.subarray(102)),error);
  const seen = new Set();
  for (const i of [8,14,20]) {
    const addr=b.slice(i,i+6);
    check((addr[5]&192)===192 && !erased(addr) && (addr[5]!==192 || addr.slice(0,5).some(Boolean)),error);
    seen.add(addr.join());
  }
  check(seen.size===3,error);
  for (const i of [26,62]) {
    check(equal(b.slice(i,i+4),new Uint8Array([67,51,88,+(i===62)])),error);
    for (const j of [i+4,i+20]) {
      const field=b.slice(j,j+16);
      check(!erased(field) && field.some(Boolean),error);
      seen.add(field.join());
    }
  }
  check(seen.size===7,error);
}

// Validate the ESP image trailer before reading its embedded provisioning slots.
export async function espSize(app) {
  const error='Unrecognized or damaged ESP32-S3 application.';
  check(app[0]===233 && app[1]>0 && app[1]<=16 && view(app).getUint16(12,true)===9 &&
    app[23]===1 && equal(app.slice(80,96),ascii('esp32-rmk-dongle')),error);
  let at=24, xor=239;
  for (let i=0;i<app[1];i++) {
    check(at+8<=app.length,error);
    const end=at+8+view(app).getUint32(at+4,true);
    check(end<=app.length && end<=0x300000,error);
    for(at+=8;at<end;at++) xor^=app[at];
  }
  at|=15;
  check(app[at]===xor && equal(await digest(app.subarray(0,at+1)),app.subarray(at+1,at+33)),error);
  return at+33;
}

// PR #9, 80bde56, standard 16 MiB build only. Xtensa split the address
// literal into low 32 and high 16 bits. Never scan for candidate addresses.
async function migrate(app) {
  const error='Unsupported legacy build. Keep your original firmware and backup.';
  check(app.length===1145088,error);
  const masked=app.slice(0,-33);
  const records=[0,1].map(i=>{
    const start=slot(masked,'CNX-LTK-RX'+i+'-V01!');
    const record=masked.slice(start,start+36);
    masked.fill(0,start,start+36);
    return record;
  });
  const ids=new Uint8Array(18);
  ids.set(app.slice(488744,488748));
  ids.set(app.slice(488736,488738),4);
  ids.set(app.slice(60747,60759),6);
  for (const [at,start,n] of [[488744,0,4],[488736,4,2],[60747,6,12],[496276,6,4],
      [496288,12,4],[496197,10,2],[496201,16,2],[496272,10,2],[496284,16,2]]) {
    check(equal(app.slice(at,at+n),ids.slice(start,start+n)),error);
    masked.fill(0,at,at+n);
  }
  check(await sha(masked)===OLD_APP,error);
  return identity(ids,records);
}

export async function verifyRelease(files, manifest) {
  for (const name of ['app','table','left','right']) {
    check(files[name].length===manifest[name].size && await sha(files[name])===manifest[name].sha256,
      'Invalid release file. Reload the updater.');
  }
  check(await espSize(files.app)===files.app.length && files.app.length<=0x300000 &&
    files.table.length===3072,'Bad release bounds.');
  return {...files,version:manifest.version,halfVersion:manifest.halfVersion};
}

export async function verifyBoard(flash) {
  check(flash.length===SIZE && await sha(flash.subarray(0,15104))===BOOT_SHA,
    'Expected the standard LilyGO receiver bootloader. No conversion of stock boards.');
}

export async function inspect(flash, release) {
  await verifyBoard(flash);
  const table=flash.slice(TABLE,TABLE+3072);
  check(erased(flash.subarray(TABLE+3072,TABLE+SECTOR)), 'Unexpected data after partition table.');
  const legacy=await sha(table)===OLD_TABLE;
  check(legacy || equal(table,release.table),'Unsupported partition table.');
  const size=await espSize(flash.subarray(APP,APP+0x300000));
  const app=flash.slice(APP,APP+size);
  let id=flash.slice(ID,ID+SECTOR);
  if (legacy) {
    const recovered=await migrate(app);
    // A previous rollback keeps the validated identity and its existing history.
    check(equal(recovered,id) || (erased(id) && erased(flash.subarray(HISTORY,STORE))),
      'New storage area is in use. Update stopped.');
    id=recovered;
  } else {
    validateIdentity(id);
    check(release.known.includes(await sha(app)),'Unknown receiver release. Refresh the installer.');
  }
  return {legacy,id,app,current:equal(app,release.app)};
}

export function updatePlan(state,release) {
  if (state.current) return [];
  const plan=state.legacy?[[ID,state.id],[TABLE,release.table]]:[];
  return [...plan,[APP,release.app]];
}

// Even when recovering from a torn write, never replace the bootloader,
// settings, NVS, battery journal or unrelated flash from an old snapshot.
export async function rollbackPlan(flash,backup,release) {
  await verifyBoard(flash);
  const old=await inspect(backup,release);
  const id=flash.slice(ID,ID+SECTOR);
  if (!equal(id,old.id)) {
    // A partial identity-sector write can only be recovered before the app changes.
    check(old.legacy && equal(flash.subarray(APP,APP+old.app.length),old.app) &&
      id.every((v,i)=>v===255 || v===old.id[i]),
      'Receiver identity differs from backup.');
  }
  const plan=[[APP,old.app]];
  if (old.legacy) {
    plan.push([TABLE,backup.slice(TABLE,TABLE+3072)]);
    if (!equal(id,old.id)) plan.push([ID,backup.slice(ID,ID+SECTOR)]);
  }
  else if (!equal(flash.subarray(TABLE,TABLE+SECTOR),backup.subarray(TABLE,TABLE+SECTOR)))
    plan.push([TABLE,backup.slice(TABLE,TABLE+SECTOR)]);
  return plan;
}

export async function apply(device,plan,mac,progress,readBack=(at,n)=>device.read(at,n)) {
  check(await device.mac()===mac,'Receiver changed. Reconnect.');
  for (const [at,data] of plan) {
    check((at===APP && data.length>0 && data.length<=0x300000) ||
      (at===TABLE && [3072,SECTOR].includes(data.length)) ||
      (at===ID && data.length===SECTOR),'Unsafe write bounds.');
  }
  for (const [at,data] of plan) {
    const bytes=new Uint8Array(align(data.length)).fill(255);
    bytes.set(data);
    progress('Writing '+(at===ID?'identity':at===TABLE?'partition table':'receiver firmware'));
    await device.write(at,bytes);
    check(equal(await readBack(at,bytes.length),bytes),'Flash verification failed. Restore the saved backup.');
  }
}

export function halfImage(template,id,side) {
  validateIdentity(id);
  check(side===0 || side===1,'Select a side.');
  const bytes=template.slice();
  const addr=slot(bytes,'CNX-ADDRESS-V01!'),bond=slot(bytes,'CNX-LTK-NRF-V01!');
  check(!bytes.slice(addr,addr+12).some(Boolean) && !bytes.slice(bond,bond+36).some(Boolean),
    'Invalid half template.');
  bytes.set(id.slice(8,14),addr);
  bytes.set(id.slice(14+side*6,20+side*6),addr+6);
  bytes.set(id.slice(26+side*36,62+side*36),bond);
  const count=Math.ceil(bytes.length/256), uf=new Uint8Array(count*512);
  check(count>0 && 4096+count*256<=0x90000,'Invalid half size.');
  for(let i=0;i<count;i++) {
    const v=new DataView(uf.buffer,512*i,512);
    [0x0a324655,0x9e5d5157,0x2000,4096+i*256,256,i,count,0xada52840]
      .forEach((w,j)=>v.setUint32(4*j,w,true));
    uf.fill(255,512*i+32,512*i+288);
    uf.set(bytes.subarray(i*256,i*256+256),512*i+32);
    v.setUint32(508,0x0ab16f30,true);
  }
  return uf;
}
