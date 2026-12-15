// This module has no device, DOM or network access. Byte offsets are absolute.
export const SIZE = 0x1000000, APP = 0x10000, TABLE = 0x8000, ID = 0xe7f000;
export const SECTOR = 4096, HISTORY = 0xe80000, STORE = 0xf00000;
const BOOT_SHA = '2a71d69b471e20c2bac7fb469f3c6a807b3ebee780e348e5889db0da849ca363';
const OLD_TABLE = '4343e27db1e5c77da9acdae36fb9422abf8611e1f7fec0b23bf228d2601c1ed8';
const OLD_APP = '816d2a3add28d3ff42276e7620a277487e60d82d16ed92ec29d6cace4dd86a4f';
export const ascii = text => new TextEncoder().encode(text);
export const equal = (a,b) => a.length === b.length && a.every((v,i) => v === b[i]);
const erased = a => a.every(x=>x===255);
const digest = async a => new Uint8Array(await crypto.subtle.digest('SHA-256',a));
export const sha = async a => Array.from(await digest(a),v=>v.toString(16).padStart(2,'0')).join('');
const view = b => new DataView(b.buffer,b.byteOffset,b.length);
export const align = n => Math.ceil(n/SECTOR)*SECTOR;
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

function crc(bytes,c=-1) {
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

export function validateIdentity(b) {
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
export async function espSize(app,ensure=null) {
  const error='Unrecognized or damaged ESP32-S3 application.';
  check(app[0]===233 && app[1]>0 && app[1]<=16 && view(app).getUint16(12,true)===9 &&
    app[23]===1 && equal(app.slice(80,96),ascii('esp32-rmk-dongle')),error);
  let at=24, xor=239;
  for (let i=0;i<app[1];i++) {
    check(at+8<=app.length,error);
    if(ensure)await ensure(at+8);
    const end=at+8+view(app).getUint32(at+4,true);
    check(end<=app.length && end<=0x300000,error);
    if(ensure)await ensure(end);
    for(at+=8;at<end;at++) xor^=app[at];
  }
  at|=15;
  check(at+33<=app.length,error);
  if(ensure)await ensure(at+33);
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
  check(flash.length===SIZE,'Incomplete flash image.');
  await verifyBootloader(flash);
}

export async function verifyBootloader(prefix) {
  check(await sha(prefix.subarray(0,15104))===BOOT_SHA,
    'Expected the standard LilyGO receiver bootloader. No conversion of stock boards.');
}

export const SLOTS=[0x310000,0x610000], META=0x910000;
const SINGLE_TABLE='318d89947e5bb6c81c4bdc67638d14258cb0056416cd1105881418a30529bace';
const metadata=i=>META+i*SECTOR;
const sector=(flash,at)=>flash.slice(at,at+SECTOR);
const empty=()=>new Uint8Array(SECTOR).fill(255);

// ESP-IDF OTA selection CRC covers the little-endian sequence only.
export function selection(seq,state=0) {
  const row=empty(), v=view(row);
  v.setUint32(0,seq,true);
  v.setUint32(24,state,true);
  v.setUint32(28,crc(row.subarray(0,4),0),true);
  return row;
}

export function selected(records) {
  check(records.length===2*SECTOR,'Incomplete boot records.');
  const rows=[];
  for(const i of [0,1]) {
    const row=sector(records,i*SECTOR);
    if(erased(row))continue;
    const seq=view(row).getUint32(0,true), state=view(row).getUint32(24,true);
    check(seq>0 && seq<0xffffffff && (seq-1)%2===i && state<=4 && equal(row,selection(seq,state)),
      'Damaged boot record. Restore the verified backup.');
    if(state<3)rows.push({seq,state});
  }
  rows.sort((a,b)=>b.seq-a.seq);
  const [top,prior]=rows;
  if(!top)return {seq:0,at:APP,trial:false};
  check(!prior || (prior.state===2 && top.seq===prior.seq+1),'Inconsistent boot records.');
  check(top.state===2 || prior || top.seq===1,'Missing fallback record.');
  return {seq:top.seq,at:SLOTS[(top.seq-1)%2],trial:top.state<2};
}

async function application(flash,at) {
  const bytes=flash.subarray(at,at+0x300000);
  return bytes.slice(0,await espSize(bytes));
}

export async function inspect(flash, release) {
  await verifyBoard(flash);
  const table=flash.slice(TABLE,TABLE+3072);
  check(erased(flash.subarray(TABLE+3072,TABLE+SECTOR)), 'Unexpected data after partition table.');
  const hash=await sha(table), legacy=hash===OLD_TABLE, single=hash===SINGLE_TABLE;
  const migrateTable=legacy||single;
  check(migrateTable || equal(table,release.table),'Unsupported partition table.');
  if(migrateTable)check(erased(flash.subarray(SLOTS[0],META+2*SECTOR)),
    'The new app slots are in use. Restore the saved backup before retrying.');
  const active=selected(flash.subarray(META,META+2*SECTOR));
  const app=await application(flash,active.at);
  let id=sector(flash,ID);
  if (legacy) {
    const recovered=await migrate(app);
    check(equal(recovered,id) || (erased(id) && erased(flash.subarray(HISTORY,STORE))),
      'New storage area is in use. Update stopped.');
    id=recovered;
  } else {
    validateIdentity(id);
    // A PR #9 migration keeps its personalized factory fallback intact.
    if(!release.known.includes(await sha(app))) {
      check(!single && active.at===APP && equal(await migrate(app),id),'Unknown receiver release.');
    }
  }
  return {...active,legacy,migrateTable,id,app,current:equal(app,release.app)};
}

export function updatePlan(state,release) {
  if (state.current) return [];
  check(!state.trial,'Complete the pending trial boot before another update.');
  check(state.seq<0xfffffffe,'Boot sequence exhausted.');
  const next=state.seq%2, plan=[];
  if(state.legacy)plan.push([ID,state.id]);
  // Verify each write before advancing. The selection record is always last.
  if(state.migrateTable)plan.push([TABLE,release.table]);
  plan.push([SLOTS[next],release.app],[metadata(next),selection(state.seq+1)]);
  return plan;
}

// A MAC-bound full backup may repair a torn table or trial. Restore only the
// old app, selection records and table. Never roll back settings or history.
export async function rollbackPlan(flash,backup,release) {
  await verifyBoard(flash);
  const old=await inspect(backup,release);
  check(!old.trial,'Choose the backup made before the trial.');
  const id=sector(flash,ID);
  if (!equal(id,old.id)) {
    check(old.legacy && equal(flash.subarray(APP,APP+old.app.length),old.app) &&
      id.every((v,i)=>v===255 || v===old.id[i]),'Receiver identity differs from backup.');
  }
  const plan=[];
  if(!equal(flash.subarray(old.at,old.at+old.app.length),old.app))plan.push([old.at,old.app]);
  // First make the known-good selection bootable, then remove its successor.
  for(const i of [(old.seq+1)%2,old.seq%2]) {
    const at=metadata(i);
    if(!equal(sector(flash,at),sector(backup,at)))plan.push([at,sector(backup,at)]);
  }
  if(!equal(sector(flash,TABLE),sector(backup,TABLE)))plan.push([TABLE,sector(backup,TABLE)]);
  if(old.migrateTable) {
    // These slots were proven blank by inspect(backup). Refuse to clear data
    // outside the range this migration can have written.
    const end=SLOTS[0]+align(release.app.length);
    const staged=flash.subarray(SLOTS[0],end);
    check(staged.every((v,i)=>v===255 || v===release.app[i]) &&
      erased(flash.subarray(end,META)) && erased(sector(flash,META+SECTOR)),
      'Unrecognized data in the trial slots. Use the installer and backup from the same update.');
    if(!erased(flash.subarray(SLOTS[0],end)))plan.push([SLOTS[0],backup.slice(SLOTS[0],end)]);
  }
  if(!equal(id,old.id))plan.push([ID,sector(backup,ID)]);
  return plan;
}

export async function apply(device,plan,mac,progress,readBack=(at,n)=>device.read(at,n)) {
  check(await device.mac()===mac,'Receiver changed. Reconnect.');
  for (const [at,data] of plan) {
    check(([APP,...SLOTS].includes(at) && data.length>0 && data.length<=0x300000) ||
      (at===TABLE && [3072,SECTOR].includes(data.length)) ||
      ([ID,META,META+SECTOR].includes(at) && data.length===SECTOR),'Unsafe write bounds.');
  }
  for (const [at,data] of plan) {
    const bytes=new Uint8Array(align(data.length)).fill(255);
    bytes.set(data);
    progress('Writing '+(at===ID?'identity':at===TABLE?'partition table':at>=META?'boot selection':'receiver firmware'));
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
