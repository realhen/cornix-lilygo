"""Offline checks for the actual generated Rust, the virtual layout and optional build outputs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from dongle import (BASE, HERE, MODELS, digest, identities, seed_at, require, ROOT_TAG, HALF_TAG)
from receiver import storage_mapping
from models import MODEL_IDS, title_source
from generate import check, make_layout
from positions import virtual, translate, physical, rust_map, LEFT, RIGHT

def rejects(fn,*args):
    try:
        fn(*args)
    except (ValueError, FileExistsError):
        return
    raise AssertionError('Expected rejection')

def check_derivation(tmp):
    # Cross-language known-answer check. Synthetic inputs only, never a user's keys.
    addrs,records,root=identities(bytes(range(32)), 'cornix')
    code=(HERE/'keys.rs.in').read_text()
    derive=code[code.index('fn derive('):code.index('pub(super) fn install_pair')]
    (tmp/'Cargo.toml').write_text("""[package]
name="split-key-test"
version="0.0.0"
edition="2024"
[dependencies]
hmac={version="=0.13.0", default-features=false}
sha2={version="=0.11.0", default-features=false}
""")
    (tmp/'src').mkdir()
    stub="""struct LongTermKey([u8;16]);
impl LongTermKey { fn from_le_bytes(bytes: [u8;16]) -> Self { Self(bytes) } }
fn root() -> Option<[u8;32]> { Some(@ROOT@) }
""".replace('@ROOT@',str(list(root)))
    checks=['assert_eq!(derive('+str(list(a))+').unwrap().0,'+str(list(r[20:]))+');'
            for a,r in zip(addrs[1:],records,strict=True)]
    (tmp/'src/main.rs').write_text(stub+derive+'fn main(){'+' '.join(checks)+'}')
    subprocess.run(['cargo','+stable','run','--quiet','--offline'],cwd=tmp,check=True)
    print('Receiver and half key derivation matched for both sides.')

def run_tests(source):
    cornix=subprocess.check_output(['git','-C',str(source),'show',BASE+':firmware/peripherals/keyboard.toml'],text=True)
    layout=virtual()
    halves,rows,cols=check(layout)
    require((rows,cols)==(10,9),'Vial dimensions')
    _,vial,_=make_layout(layout)
    require(vial['matrix']=={'rows':10,'cols':9},'Vial matrix')
    suites=["pub mod model {"+title_source()+"}"]
    total=0
    for n,model in enumerate(MODELS):
        desc=physical(model,cornix)
        tables=translate(desc)
        cases=['assert_eq!(universal_position(2,0,0),None);', f"""
            let models = super::model::Models::new();
            let mut header = *b"RMK USB            USB OK";
            for side in 0..2 {{
                models.report(side, {MODEL_IDS[model]});
                models.render(&mut header, 1 << side);
                assert_eq!(&header[..9], b"{desc[0]:<9}");
                assert_eq!(&header[19..], b"USB OK");
                models.clear(side);
                models.render(&mut header, 1 << side);
                assert_eq!(&header[..9], b"RMK USB  ");
            }}
        """]
        for side,table in enumerate(tables):
            seen=set()
            lookup=' '.join((LEFT,RIGHT)[side]).split()
            hw=desc[1][side]
            for row,words in zip(desc[2],desc[3][0],strict=True):
                for (r,c),k in zip(row,words.split(),strict=True):
                    r-=hw['row_offset']
                    c-=hw['col_offset']
                    if 0<=r<hw['rows'] and 0<=c<hw['cols']:
                        pos=table[r][c]
                        require(pos not in seen and pos<45 and lookup[pos]==k,'Switch collision or changed base action')
                        if k=='Backspace' and 'Y' in words.split():
                            require(pos==14,'Backspace moved across profiles')
                        seen.add(pos)
                        total+=1
            for r in range(len(table)+1):
                for c in range(len(table[0])+1):
                    i=table[r][c] if r<len(table) and c<len(table[r]) else 255
                    want=f'Some(({i//9},{i%9}))' if i<45 else 'None'
                    cases.append(f'assert_eq!(universal_position({side},{r},{c}),{want});')
        suites.append(f'mod model{n} {{'+rust_map(tables)+'#[test] fn positions(){'+'\n'.join(cases)+'}}')
    with TemporaryDirectory() as tmp:
        tmp=Path(tmp).resolve()
        check_derivation(tmp)
        folder=tmp/'owner'
        a=seed_at(folder,True)
        require(identities(a)==identities(seed_at(folder)),'Owner restore')
        _,records,_=identities(a)
        _,other,_=identities(seed_at(tmp/'other',True))
        require(not {r[20:] for r in records}&{r[20:] for r in other},'Owner separation')
        require(len({identities(a,m,i)[0][1] for m in MODELS for i in range(1,6)})==65,'Pair collision')
        rejects(identities,a,'cornix',0)
        suites.append(storage_mapping(cornix)+"""
#[test]
fn round_trip_all_vial_cells() {
    let mut legacy=0;
    for row in 0..10 { for col in 0..9 {
        let (r,c)=stored(row,col);
        assert_eq!(logical(r,c),Some((row,col)));
        if r<128 {
            assert!(r<8 && c<7);
            legacy+=1;
        }
    }}
    assert_eq!(legacy,50);
    assert_eq!(logical(0,1),Some((1,1)));
    assert_eq!(logical(4,5),Some((6,0)));
    assert_eq!(logical(255,255),None);
}
""")
        rejects(seed_at,folder,True)
        (folder/'owner.private').write_bytes(b'invalid')
        rejects(seed_at,folder)
        (tmp/'suite.rs').write_text((HERE/'selection.rs').read_text()+'\n'.join(suites))
        subprocess.run(['rustc','--test','--edition=2024','suite.rs','-o','suite'],cwd=tmp,check=True)
        subprocess.run([str(tmp/'suite')],cwd=tmp,check=True)
        for src,dest in [('held.rs.in','held.rs'),('held_test.rs','release.rs')]:
            (tmp/dest).write_text((HERE.parent/'keyboard_profiles'/src).read_text().replace('@HALVES@',str(halves)))
        subprocess.run(['rustc','--edition=2024','release.rs','-o','release'],cwd=tmp,check=True)
        subprocess.run([str(tmp/'release')],cwd=tmp,check=True)
    print(len(MODELS),'models,',total,'switch positions, duplicate and disconnect release checks passed.')

def private_check(owner,rx,pairs):
    seed=seed_at(owner)
    addresses,_,root=identities(seed)
    app=(rx/'private-release/receiver.app.bin').read_bytes()
    sys.path.insert(0,str(rx/'source/scripts'))
    import personalize_cornix as api
    api.esp_layout(app)
    require(app[80:112].rstrip(b'\0')==b'esp32-rmk-dongle' and b'ESP32 RMK Dongle' in app,
            'Receiver application or USB name mismatch')
    require(seed not in app and app.count(ROOT_TAG+b'KBD2'+root)==1,'Receiver key')
    require((rx/'source/.upstream/rmk/rmk/src/split/ble/selection.rs').read_bytes()==
            (HERE/'selection.rs').read_bytes(),'Different slot logic')
    require((rx/'source/.upstream/rmk/rmk/src/split/model.rs').read_text()==title_source(),
            'Receiver model catalog mismatch')
    require((rx/'identity/addresses.private').read_bytes()==b''.join(addresses[:3]),'Receiver address file')
    board=tomllib.loads((rx/'source/firmware/receiver/keyboard.toml').read_text())
    require(board['split']['central']['ble_addr']==list(addresses[0]),'Wrong central address')
    require(board['rmk']['num_ble_profiles']==3 and board['host']['unlock_keys']==[[1,1],[1,2]],'Receiver config')
    require((rx/'private-release/manifest.json').is_file(),'Missing manifest')
    used=set()
    for directory in (rx,*pairs):
        folder=directory/'private-release'
        meta=json.loads((folder/'manifest.json').read_text())
        require(meta['base']==BASE and meta['protocol']==2,'Release version')
        for filename,sha in meta['sha256'].items():
            require(filename in ('receiver.app.bin','left.uf2','right.uf2') and
                    digest((folder/filename).read_bytes()).hex()==sha,'Release integrity')
        if directory==rx:
            continue
        addresses,records,matching_root=identities(seed,meta['model'],meta['unit'])
        require(matching_root==root and addresses[1] not in used,'Duplicate physical keyboard')
        used.add(addresses[1])
        require((directory/'identity/addresses.private').read_bytes()==b''.join(addresses),'Pair address file')
        desc=physical(meta['model'],(directory/'source/firmware/peripherals/keyboard.toml').read_text())
        sender=(directory/'source/.upstream/rmk/rmk/src/split/peripheral.rs').read_text()
        code=MODEL_IDS[meta['model']]
        require(f'SplitMessage::ModelBattery(e, {code})' in sender
                and f'current_battery_status().into(),{code},)' in ''.join(sender.split()),
                'Initial or periodic model report mismatch')
        require(translate(desc)==meta['physical_to_virtual'],'Outdated physical mapping')
        for side,name in enumerate(('left','right')):
            uf=(folder/(name+'.uf2')).read_bytes()
            data=b''.join(uf[k+32:k+288] for k in range(0,len(uf),512))
            index=side
            require(data.count(HALF_TAG+records[index])==1 and seed not in data and root not in data,'Incorrect private binding')
            require(all(r[20:] not in data for i,r in enumerate(records) if i!=index),'Half contains another key')
            require(addresses[index+1] in data and api.pack(data)==uf,'Wrong half address or bad UF2')
        print(meta['model'], 'matched owner and unique pair keys')
    print('Verified one receiver and',len(used)*2,'UF2s without opening USB.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--owner',type=Path)
    p.add_argument('--receiver',type=Path)
    p.add_argument('--pairs',type=Path,nargs='+')
    a=p.parse_args()
    run_tests(a.source)
    if a.owner or a.receiver or a.pairs:
        require(a.owner and a.receiver and a.pairs,'Provide all three optional arguments together')
        private_check(a.owner,a.receiver,a.pairs)
