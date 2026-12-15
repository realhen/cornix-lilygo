#!/usr/bin/env python3
"""Prepare an isolated ESP32 RMK Dongle build. Never connects to a USB device."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

from boards import BOARDS, builtin
from generate import check, generate, require
from import_rmk import load

BASE='af61f5bd0fd0e7e7b20655d15713aa25fbfef710'
BOOT='bootloader/.pio/build/T-Dongle-S3/bootloader.bin'
BOOT_HASH='2a71d69b471e20c2bac7fb469f3c6a807b3ebee780e348e5889db0da849ca363'

def stage(source,out,archive):
    require(not out.exists() and not out.is_symlink(),'Choose a fresh output directory')
    require(not any((p/'.git').exists() or p.name in ('.git','outputs') for p in (out,*out.parents)),
            'Build outside Git and shared output directories')
    require(source.is_dir() and out!=source and source not in out.parents,'Choose a separate build directory')
    tree=out/'source'
    payload=subprocess.check_output(['git','-C',str(source),'archive','--format=tar',BASE])
    out.mkdir(mode=0o700)
    tree.mkdir(mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(payload)) as tf:
        tf.extractall(tree,filter='data')
    args=[sys.executable,'-B','scripts/prepare.py','--set',str(out/'identity')]
    if archive:
        args.extend(['--archive',str(archive.resolve())])
    subprocess.run(args,cwd=tree,check=True)
    return tree

def build(args):
    if args.list:
        print('Name        Keys   Hardware')
        print('cornix        50   Original Cornix LP nRF52840')
        for model in BOARDS:
            desc=builtin(model)
            check(desc)
            print(f'{model:12} {sum(map(len,desc[2])):3}   nice!nano v2, experimental')
        return
    if args.rmk:
        require(not args.model and args.label,'Supply --label with --rmk, omit the model')
        desc=load(args.rmk,args.label)
    else:
        require(args.model and not args.label,'Choose a model or use --rmk with --label')
        desc=None if args.model=='cornix' else builtin(args.model)
    if desc:
        check(desc)
    require(args.out is not None,'Supply --out outside the source checkout')
    out=args.out.expanduser().resolve()
    source=args.source.expanduser().resolve()
    tree=stage(source,out,args.archive)
    meta=generate(tree,desc) if desc else {'name':'Cornix LP','keys':50}
    meta.update(source=BASE,profile=args.model or 'imported')
    (out/'profile.json').write_text(json.dumps(meta,indent=2)+'\n')
    print(json.dumps(meta),flush=True)
    if not args.build:
        print('Prepared only. Inspect the two keyboard.toml files in',tree/'firmware')
        return
    boot=source/BOOT
    if boot.is_file() and hashlib.sha256(boot.read_bytes()).hexdigest()==BOOT_HASH:
        (tree/BOOT).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(boot,tree/BOOT)
    else:
        subprocess.run(['pio','run','-d','bootloader'],cwd=tree,check=True)
    for script in ('build_halves.sh','build_lilygo.sh'):
        subprocess.run(['bash','scripts/'+script],cwd=tree,check=True)
    cmd=[sys.executable,'-B','scripts/personalize_cornix.py']
    subprocess.run(cmd+['--self-test'],cwd=tree,check=True)
    if args.personalize:
        folder=out/'identity/bonds'
        subprocess.run(cmd+['--create','--private-dir',str(folder)],cwd=tree,check=True)
        dest,=folder.glob('release-*')
        shutil.copyfile(out/'profile.json',dest/'profile.json')
        print('Private matching set:',dest)
    else:
        print('Build and offline checks complete. Templates are unpaired and must not be flashed.')

if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('model',nargs='?',choices=['cornix',*BOARDS])
    p.add_argument('--list',action='store_true')
    p.add_argument('--source',type=Path,default=Path.cwd(),help='Public esp32-rmk-dongle Git clone')
    p.add_argument('--out',type=Path,help='New private build directory outside Git')
    p.add_argument('--archive',type=Path,help='Optional pinned RMK tarball for offline preparation')
    p.add_argument('--rmk',type=Path,help='Import a compatible RMK keyboard.toml')
    p.add_argument('--label',help='Display label for imported board (1–9 uppercase letters, digits or spaces)')
    p.add_argument('--build',action='store_true',help='Compile receiver and halves and check the images')
    p.add_argument('--personalize',action='store_true',help='Generate new private keys and three personal images')
    args=p.parse_args()
    if args.personalize and not args.build:
        p.error('--personalize requires --build')
    try:
        build(args)
    except (OSError,ValueError,TypeError,KeyError,subprocess.CalledProcessError) as e:
        p.exit(1,'Build stopped: '+str(e)+'\n')
