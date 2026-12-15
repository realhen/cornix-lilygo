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
from receiver import receiver, ROOT_TAG
from models import patch_half

MODELS=('cornix',*BOARDS)
HALF_TAG=b'RMK-USB-NR-V002!'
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

def identities(seed,model=None,unit=1):
    """Identifiers are generated per owner, model and physical copy without a slot list."""
    require(len(seed)==32 and (model is None or model in MODELS) and 1<=unit<2**32,'Invalid identity')
    def field(label):
        return hmac.digest(seed,b'RMK-v2/'+label,'sha256')
    root=field(b'receiver-key')
    def address(raw):
        addr=raw[:5]+bytes([raw[5]|192])
        require(0xc00000000001<int.from_bytes(addr,'little')<0xfffffffffffe,'Invalid static address')
        return addr
    rx=address(field(b'receiver-address'))
    base=address(field(b'pair/'+(model or 'unused').encode()+unit.to_bytes(4,'little')))
    peers=[bytes([(base[0]&254)|side])+base[1:] for side in (0,1)]
    require(rx not in peers,'Address collision')
    records=[b'C3X'+bytes([i])+field(b'epoch/'+addr)[:16]+hmac.digest(root,b'split-ltk-v2'+addr,'sha256')[:16]
             for i,addr in enumerate(peers)]
    fields={f for r in records for f in (r[4:20],r[20:])}
    require(len(fields)==4 and not fields & {bytes(16),b'\xff'*16},'Key collision')
    return [rx,*peers],records,root

def configure(tree,addresses):
    # Replace the temporary addresses emitted by scripts/prepare.py, never any user set.
    identity=tree.parent/'identity/addresses.private'
    raw=identity.read_bytes()
    require(len(raw)==18,'Unexpected address file')
    values=addresses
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
    patch_half(rmk,model)
    # Retain RMK's short advertising bursts and key-triggered retry when disconnected.
    # The seeking packet identifies a candidate. It can never grant keyboard access.
    path=rmk/'split/ble/peripheral.rs'
    replace(path,'let directed = Adv::Directed(Address::random(addr));',
            '''let directed = Adv::SplitPeripheral { id: 0x80 | ((addr[0] & 0x3f) << 1) | id as u8 };''')
    replace(rmk/'split/ble/security.rs','CNX-LTK-NRF-V01!',HALF_TAG.decode())
    return {'model':model,'keys':sum(map(len,desc[2])),'physical_to_virtual':tables}

def personalize_rx(api,folder,root):
    path=folder/'receiver'/api.RX
    blob=path.read_bytes()
    api.check_hash(path,blob)
    regions,_,_=api.esp_layout(blob)
    app=bytearray(blob)
    require(len(root)==32 and root not in (bytes(32),b'\xff'*32),'Invalid receiver key')
    j=api.slot(blob,ROOT_TAG,regions)
    app[j:j+36]=b'KBD2'+root
    _,pos,checksum=api.esp_layout(app,verify=False)
    app[pos]=checksum
    app[-32:]=digest(app[:-32])
    api.esp_layout(app)
    require(app.count(ROOT_TAG+b'KBD2'+root)==1,'Receiver readback failed')
    return bytes(app)

def personalize_pair(api,folder,records):
    images={}
    for side,name in enumerate(api.SIDES):
        stem=folder/'halves'/('cornix-'+name)
        blob=stem.with_suffix('.bin').read_bytes()
        uf=stem.with_suffix('.uf2')
        api.check_hash(uf,uf.read_bytes())
        require(api.pack(blob)==uf.read_bytes(),'Template binary mismatch')
        j=api.slot(blob,HALF_TAG,[(0,len(blob))])
        index=side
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
    require((pair and a.model) or (not pair and not a.model and a.unit==1),'Only halves use --model or --unit')
    seed=seed_at(a.owner)
    addresses,records,root=identities(seed,a.model,a.unit)
    out=a.out.expanduser().resolve()
    require(a.owner not in out.parents,'Keep builds separate from owner backups')
    source=a.source.expanduser().resolve()
    tree=stage(source,out,a.archive)
    configure(tree,addresses)
    meta=halves(tree,a.model) if pair else receiver(tree, source)
    meta.update(base=BASE,unit=a.unit,protocol=2,role=a.operation)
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
        images=personalize_pair(api,folder,records)
        require(all(root not in data for data in images.values()),'Receiver key in half')
    else:
        images={'receiver.app.bin':personalize_rx(api,folder,root)}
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
    parser.add_argument('--unit',type=int,default=1)
    parser.add_argument('--model',choices=MODELS)
    parser.add_argument('--source',type=Path,default=Path.cwd())
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--out',type=Path)
    try:
        main(parser.parse_args())
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as exc:
        parser.exit(1,'Build stopped. '+str(exc)+'\n')
