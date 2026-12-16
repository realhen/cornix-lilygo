"""Generate both RMK targets from one checked board description in a fresh staging area."""
import hashlib
import json
from pathlib import Path
import re
import tomllib
from boards import PINS

def require(ok, why):
    if not ok:
        raise ValueError(why)

def check(desc):
    label, sides, mapping, layers = desc
    require(re.fullmatch('[A-Z0-9 ]{1,9}',label) and label.strip(), 'Use a short uppercase display label')
    require(len(sides)==2,'Expected left then right')
    occupied, usable, halves = set(), set(), []
    next_encoder = 0
    for side in sides:
        rows,cols,r,c = (side[k] for k in ('rows','cols','row_offset','col_offset'))
        require(all(type(v)==int and v>=0 for v in (rows,cols,r,c))
                and 0 < rows*cols <= 62 and rows+r<=16 and cols+c<=16, 'Invalid half dimensions')
        m = side['matrix']
        region = {(r+i,c+j) for i in range(rows) for j in range(cols)}
        require(not occupied & region,'Overlapping matrices')
        occupied |= region
        if m.get('matrix_type','normal')=='direct_pin':
            require(set(m)<= {'matrix_type','direct_pins','direct_pin_low_active'} and
                    type(m.get('direct_pin_low_active',True))==bool,'Unsupported direct pin options')
            direct=m['direct_pins']
            require(len(direct)==rows and all(len(row)==cols for row in direct),'Wrong direct pin shape')
            pins=[p for row in direct for p in row if p!='_']
            usable.update((i,j) for i,j in region if direct[i-r][j-c]!='_')
        else:
            require(m.get('matrix_type','normal')=='normal' and set(m)<=
                    {'matrix_type','row_pins','col_pins','row2col'} and type(m.get('row2col',False))==bool,
                    'Unsupported matrix options')
            require(len(m['row_pins'])==rows and len(m['col_pins'])==cols,'Wrong matrix pin count')
            pins=m['row_pins']+m['col_pins']
            usable |= region
        device=side.get('input_device',{})
        require(set(device)<= {'encoder'} and len(device.get('encoder',[]))<=1,'Only one encoder per side is supported')
        encoder_id=255
        for enc in device.get('encoder',[]):
            require(set(enc)=={'pin_a','pin_b','phase','resolution','internal_pullup'}
                    and enc['phase']=='resolution' and enc['resolution']==4 and enc['internal_pullup'] is True,
                    'Only four-step pull-up encoders are supported')
            pins.extend([enc['pin_a'],enc['pin_b']])
            encoder_id=next_encoder
            next_encoder+=1
        halves.append((r,c,rows,cols,encoder_id))
        require(len(set(pins))==len(pins) and set(pins)<=set(PINS.values()),'Overlapping or unsupported nice!nano pins')
        require(side.get('battery',{})=={'battery_adc_pin':'vddh'},'Expected nice!nano v2 battery measurement')
    require(next_encoder != 1 or halves[0][-1] == 0,'Single encoder must be on the left')
    positions=[p for row in mapping for p in row]
    require(len(positions)>=2 and len(set(positions))==len(positions) and set(positions)<=usable,
            'Invalid, duplicated or unwired layout positions')
    require(all(any((r<=i<r+rows and c<=j<c+cols) for i,j in positions)
                for r,c,rows,cols,_ in halves),'Both sides must have keys')
    require(1<=len(layers)<=10,'Expected one to ten layers')
    for layer in layers:
        require(len(layer)==len(mapping) and all(len(line.split())==len(row) for line,row in zip(layer,mapping)),
                'Layer shape differs from physical layout')
        for key in ' '.join(layer).split():
            require(re.fullmatch(r'[A-Za-z0-9_]+|(?:MO|LT)\(\d+(?:,[A-Za-z0-9_]+)?\)',key),'Unsupported key '+key)
            if '(' in key:
                require(int(re.search(r'\d+',key)[0])<len(layers),'Layer out of range')
    return halves, max(p[0] for p in occupied)+1,max(p[1] for p in occupied)+1

def make_layout(desc):
    label,sides,mapping,layers=desc
    halves,rows,cols=check(desc)
    encoders=halves[0][-1]!=255
    text=[]
    dump=json.dumps
    for part in sides:
        text.append('[[split.peripheral]]')
        for key in ('rows','cols','row_offset','col_offset'):
            text.append(f'{key} = {part[key]}')
        for k in ('battery','matrix'):
            text.append('[split.peripheral.'+k+']')
            text.extend(f'{key} = {dump(value)}' for key,value in part[k].items())
        if part.get('input_device', {}).get('encoder'):
            text.append('[[split.peripheral.input_device.encoder]]')
            text.extend(f'{k} = {dump(v)}' for k,v in part['input_device']['encoder'][0].items())
    text.extend(['[layout]',f'rows = {rows}',f'cols = {cols}','map = """'])
    vial_rows=[]
    maxwidth=max(map(len,mapping))
    for row in mapping:
        text.append(' '.join(f'({r},{c})' for r,c in row))
        keys=[f'{r},{c}' for r,c in row]
        start=(maxwidth-len(row))/2
        vial_rows.append(([{'x':start}] if start else [])+keys[:len(row)//2]+[{'x':1}]+keys[len(row)//2:])
    if encoders:
        vial_rows.append([f'{i},{d}'+'\n'*9+'e' for i in range(sum(h[-1]!=255 for h in halves)) for d in (0,1)])
    text.extend(['"""','[keymap]','layers = 10'])
    for layer in layers:
        text.extend(['[[keymap.layer]]','keys = """',*layer,'"""'])
        if encoders:
            text.append('encoders = '+dump([['AudioVolUp','AudioVolDown'],['MouseWheelDown','MouseWheelUp']][:sum(h[-1]!=255 for h in halves)]))
    vial=dict(name=label,productId='0x4643',vendorId='0x4C4B',lighting='none',
              matrix=dict(rows=rows,cols=cols),layouts=dict(keymap=vial_rows))
    return '\n'.join(text)+'\n',vial,halves

def replace(path,old,new):
    text=path.read_text()
    require(text.count(old)==1,'Unexpected source version in '+path.name)
    path.write_text(text.replace(old,new))

def generate(root,desc, *, native_storage=False):
    label,sides,mapping,layers=desc
    layout,vial,halves=make_layout(desc)
    signature=json.dumps([label,sides,mapping],sort_keys=True).encode()
    uid=hashlib.sha256(b'ESP32 RMK Dongle profile v1\0'+signature).digest()[:8]
    unlock=[list(p) for row in mapping for p in row][:2]
    for target in ('receiver','peripherals'):
        directory=root/'firmware'/target
        file=directory/'keyboard.toml'
        head,sep,_=file.read_text().partition('[[split.peripheral]]')
        require(sep and 'name = "Cornix LP"' in head, 'Expected a fresh prepared tree')
        head=head.replace('name = "Cornix LP"',f'name = "{label}"')
        head=head.replace('manufacturer = "Jezail Funder"','manufacturer = "RMK"')
        head=head.replace('unlock_keys = [[1, 3], [1, 4]]','unlock_keys = '+json.dumps(unlock))
        head=head.replace('channel_size = 64','channel_size = 128')
        head='\n'.join(line for line in head.splitlines() if not line.startswith('#'))
        generated=head+'\n'+layout
        require(tomllib.loads(generated)['split']['peripheral']==sides,'Generated hardware mismatch')
        file.write_text(generated)
        (directory/'vial.json').write_text(json.dumps(vial,indent=2)+'\n')
        replace(directory/'build.rs','0xB9, 0xBC, 0x09, 0xB2, 0x9D, 0x37, 0x4C, 0xEA',
                ', '.join(hex(i) for i in uid))
    replace(root/'scripts/check_lilygo_vial.py','b9bc09b29d374cea',uid.hex())
    replace(root/'tests/vial_entry_test.py','b9bc09b29d374cea',uid.hex())
    replace(root/'src/lib.rs','b"CORNIX LP"',f'b"{label}"')
    rmk=root/'.upstream/rmk/rmk/src'
    # Upstream resolves every peripheral's ADC using the *central* chip.
    # Only the two nRF52840 peripherals use VDDH, never the ESP32-S3.
    replace(rmk.parent.parent/'rmk-config/src/resolved/hardware.rs',
            'BatteryConfig::resolve(self.resolve_battery_config(Some(id))?, &chip)',
            'BatteryConfig::resolve(self.resolve_battery_config(Some(id))?, &ChipModel { '
            'series: ChipSeries::Nrf52, chip: "nrf52840".into(), board: None })')
    held=Path(__file__).with_name('held.rs.in').read_text().replace('@HALVES@',str(halves))
    (rmk/'cornix_held.rs').write_text(held)
    # Incompatible maps must not read another keyboard's Vial records.
    marker='hash = fnv_hash(hash, env!("RMK_FEATURES").as_bytes());'
    if not native_storage:
        replace(rmk/'storage/schema.rs',marker,marker+'\n    hash = fnv_hash(hash, b"'+uid.hex()+'");')
    return {'name':label,'keys':sum(map(len,mapping)),'matrix':vial['matrix'],'vial_id':uid.hex(),
            'unlock':unlock,'encoders':sum(x[-1]!=255 for x in halves)}
