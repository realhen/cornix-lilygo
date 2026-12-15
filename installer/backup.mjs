import {SIZE,ascii,check,equal} from './core.mjs';

const magic=ascii('LGOBAK01');
const random=n=>crypto.getRandomValues(new Uint8Array(n));

async function key(password,salt) {
  check(password.length>=12,'Use at least 12 characters for the backup password.');
  const source=await crypto.subtle.importKey('raw',ascii(password),'PBKDF2',false,['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:600000,hash:'SHA-256'},
    source,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
}

// Bind backups to the MAC read from the chip using authenticated additional data.
export async function seal(flash,mac,password) {
  check(flash.length===SIZE,'Incomplete backup.');
  const salt=random(16),iv=random(12);
  const sealed=await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:ascii(mac)},
    await key(password,salt),flash);
  const bytes=new Uint8Array(36+sealed.byteLength);
  bytes.set(magic); bytes.set(salt,8); bytes.set(iv,24); bytes.set(new Uint8Array(sealed),36);
  return bytes;
}

export async function openBackup(bytes,mac,password) {
  check(bytes.length===SIZE+52 && equal(bytes.slice(0,8),magic),'Invalid backup format.');
  try {
    return new Uint8Array(await crypto.subtle.decrypt({
      name:'AES-GCM',iv:bytes.slice(24,36),additionalData:ascii(mac)
    },await key(password,bytes.slice(8,24)),bytes.subarray(36)));
  } catch {
    throw new Error('Incorrect password, damaged file or backup from another receiver.');
  }
}
