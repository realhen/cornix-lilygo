#!/usr/bin/env python3
"""Offline, owner-specific builds. No USB access, discovery or flashing on the computer."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'keyboard_profiles'))
from build import stage, BASE, BOOT, BOOT_HASH
from generate import generate, require, replace
from positions import BOARDS, physical, translate, patch_sender, virtual
from receiver import receiver, TAGS

MODELS=('cornix',*BOARDS)
HALF_TAG=b'RMK-USB-NR-V001!'
MAGIC=b'ESP32-RMK-USB-v1\0'

def digest(b):
    return hashlib.sha256(b).digest()

def private_file(path, data):
    with path.open('xb') as f:
        os.fchmod(f.fileno(),0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())

def seed_at(folder, create=False):
    require(folder.is_absolute() and not folder.is_symlink() and folder==folder.resolve(),
            'Use an absolute, non-symlink owner directory')
    require(not any(p.name in ('.git','outputs') or (p/'.git').exists() for p in (folder,*folder.parents)),
            'Keep the owner directory outside Git and outputs')
    if create:
        folder.mkdir(mode=0o700)
        data=MAGIC+secrets.token_bytes(32)
        private_file(folder/'owner.private',data+digest(data))
    path=folder/'owner.private'
    for p,kind in ((folder,stat.S_ISDIR),(path,stat.S_ISREG)):
        info=p.lstat()
        require(kind(info.st_mode) and info.st_uid==os.getuid() and not info.st_mode & 0o077,'Insecure owner path')
    data=path.read_bytes()
    require(len(data)==len(MAGIC)+64 and data.startswith(MAGIC) and digest(data[:-32])==data[-32:],
            'Damaged or incompatible owner record. Restore the original backup.')
    return data[-64:-32]

def identities(seed):
    require(len(seed)==32,'Invalid owner key')
    def field(label,i):
        return hmac.digest(seed,MAGIC+label+bytes([i]),'sha256')
    addresses=[]
    for i in range(7):
        raw=field(b'addr',i)
        addr=raw[:5]+bytes([raw[5]|192])
        require(0xc00000000000<int.from_bytes(addr,'little')<0xffffffffffff,'Invalid static address')
        addresses.append(addr)
    records=[b'C3X'+bytes([i%2])+field(b'epoch',i)[:16]+field(b'ltk',i)[:16] for i in range(6)]
    fields={f for r in records for f in (r[4:20],r[20:])}
    require(len(set(addresses))==7 and len(fields)==12 and not fields & {bytes(16),b'\xff'*16},'Identity collision')
    return addresses,records

def reserve(owner,slot,model):
    require(slot in (1,2,3) and model in MODELS,'Invalid slot or model')
    path=owner/f'slot-{slot}.txt'
    if not path.exists():
        private_file(path,(model+'\n').encode())
    require(not path.is_symlink() and path.read_text()==model+'\n','Slot already assigned to another model')

def configure(tree,addresses,slot):
    # Replace the temporary addresses emitted by scripts/prepare.py, never any user set.
    identity=tree.parent/'identity/addresses.private'
    raw=identity.read_bytes()
    require(len(raw)==18,'Unexpected address file')
    values=[addresses[0],*addresses[2*slot-1:2*slot+1]]
    require(len(values)==3,'Bad pair')
    def lit(data):
        return '['+', '.join(f'0x{x:02x}' for x in data)+']'
    for i,new in enumerate(values):
        old=lit(raw[6*i:6*i+6])
        replace(tree/'.upstream/rmk/rmk/src/cornix_commissioning.rs',old,lit(new))
        if i==0:
            replace(tree/'firmware/receiver/keyboard.toml',old,lit(new))
    identity.write_bytes(b''.join(values))

def halves(tree,model):
    desc=physical(model,(tree/'firmware/peripherals/keyboard.toml').read_text())
    tables=translate(desc)
    if model!='cornix':
        generate(tree,desc)
    rmk=tree/'.upstream/rmk/rmk/src'
    patch_sender(rmk,tables)
    replace(rmk/'split/ble/security.rs','CNX-LTK-NRF-V01!',HALF_TAG.decode())
    return {'model':model,'keys':sum(map(len,desc[2])),'physical_to_virtual':tables}

def personalize_rx(api,folder,records):
    path=folder/'receiver'/api.RX
    blob=path.read_bytes()
    api.check_hash(path,blob)
    regions,_,_=api.esp_layout(blob)
    app=bytearray(blob)
    require(len(records)==6 and len({r[20:] for r in records})==6,'Need six distinct keys')
    for i,(tag,record) in enumerate(zip(TAGS,records,strict=True)):
        require(len(record)==36 and record[:4]==b'C3X'+bytes([i%2]),'Invalid receiver record')
        j=api.slot(blob,tag,regions)
        app[j:j+36]=record
    _,pos,checksum=api.esp_layout(app,verify=False)
    app[pos]=checksum
    app[-32:]=digest(app[:-32])
    api.esp_layout(app)
    require(all(app.count(record)==1 for record in records),'Receiver readback failed')
    return bytes(app)

def personalize_pair(api,folder,records,slot):
    images={}
    for side,name in enumerate(api.SIDES):
        stem=folder/'halves'/('cornix-'+name)
        blob=stem.with_suffix('.bin').read_bytes()
        uf=stem.with_suffix('.uf2')
        api.check_hash(uf,uf.read_bytes())
        require(api.pack(blob)==uf.read_bytes(),'Template binary mismatch')
        j=api.slot(blob,HALF_TAG,[(0,len(blob))])
        index=(slot-1)*2+side
        record=records[index]
        require(len(record)==36 and record[:4]==b'C3X'+bytes([side]),'Invalid half record')
        image=blob[:j]+record+blob[j+36:]
        payload=api.pack(image)
        unpacked=b''.join(payload[k+32:k+288] for k in range(0,len(payload),512))
        require(unpacked==image.ljust(len(unpacked),b'\xff') and unpacked.count(record)==1 and
                all(r[20:] not in unpacked for i,r in enumerate(records) if i!=index),'Half key isolation failed')
        images[name+'.uf2']=payload
    return images

def main(a):
    os.umask(0o077)
    if a.operation=='init':
        seed_at(a.owner,True)
        print('Created private owner directory. Back up this entire directory securely.')
        return
    require(a.out is not None,'Provide a fresh --out directory')
    pair=a.operation=='halves'
    require((pair and a.slot and a.model) or (not pair and not a.slot and not a.model),
            'Supply --slot and --model only for halves')
    seed=seed_at(a.owner)
    addresses,records=identities(seed)
    out=a.out.expanduser().resolve()
    require(a.owner not in out.parents,'Keep builds separate from owner backups')
    source=a.source.expanduser().resolve()
    tree=stage(source,out,a.archive)
    configure(tree,addresses,a.slot or 1)
    meta=halves(tree,a.model) if pair else receiver(tree,addresses[1:])
    meta.update(base=BASE,slot=a.slot,protocol=1,role=a.operation)
    if not pair:
        boot=source/BOOT
        require(boot.is_file() and digest(boot.read_bytes()).hex()==BOOT_HASH,'Need the verified T-Dongle bootloader')
        (tree/BOOT).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(boot,tree/BOOT)
    script='build_halves.sh' if pair else 'build_lilygo.sh'
    subprocess.run(['bash','scripts/'+script],cwd=tree,check=True)
    sys.path.insert(0,str(tree/'scripts'))
    import personalize_cornix as api
    folder=tree/'dist/secure-templates'
    if pair:
        images=personalize_pair(api,folder,records,a.slot)
        reserve(a.owner,a.slot,a.model)
    else:
        images={'receiver.app.bin':personalize_rx(api,folder,records)}
    release=out/'private-release'
    release.mkdir(mode=0o700)
    for name,data in images.items():
        require(seed not in data,'Owner key must never be embedded')
        private_file(release/name,data)
    meta['sha256']={n:digest(b).hex() for n,b in images.items()}
    private_file(release/'manifest.json',(json.dumps(meta,indent=2)+'\n').encode())
    print('Verified private experimental release in',release)
    print('No devices accessed. Keep all images private.')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=('init','receiver','halves'))
    parser.add_argument('--owner',type=Path,required=True)
    parser.add_argument('--slot',type=int,choices=(1,2,3))
    parser.add_argument('--model',choices=MODELS)
    parser.add_argument('--source',type=Path,default=Path.cwd())
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--out',type=Path)
    try:
        main(parser.parse_args())
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as exc:
        parser.exit(1,'Build stopped. '+str(exc)+'\n')

