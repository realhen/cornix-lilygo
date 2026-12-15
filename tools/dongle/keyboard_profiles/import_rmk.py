"""Strict hardware/layout importer for a subset of RMK nice!nano v2 keyboard.toml."""
import re
import tomllib
from generate import check, require

def load(path,label):
    config=tomllib.loads(path.read_text())
    k=config['keyboard']
    require(k.get('board') in ('nice!nano_v2','nice!nano v2') or
            (k.get('chip')=='nrf52840' and 'board' not in k),
            'Expected nice!nano v2 or explicit nrf52840 with compatible wiring')
    split=config['split']
    require(split['connection']=='ble','Expected a BLE split')
    parts=[split['central'],*split['peripheral']]
    if parts[0]['rows']==parts[0]['cols']==0:
        parts=parts[1:]
    require(len(parts)==2, 'Provide two key-bearing halves, left first')
    for part in parts:
        require(set(part)<= {'rows','cols','row_offset','col_offset','matrix','input_device','battery','ble_addr'},
                'Unsupported half configuration')
        part.pop('ble_addr',None)
        part.setdefault('battery',{'battery_adc_pin':'vddh'})
        part.setdefault('row_offset',0)
        part.setdefault('col_offset',0)
    mapping=[]
    for line in config['layout']['map'].splitlines():
        if line.strip():
            require(re.fullmatch(r'(?:\s*\(\d+,\s*\d+\)\s*)+',line),'Use explicit layout coordinates')
            mapping.append([(int(r),int(c)) for r,c in re.findall(r'\((\d+),\s*(\d+)\)',line)])
    layers=[]
    for layer in config['keymap']['layer']:
        require(set(layer)<= {'name','keys','encoders'}, 'Unsupported layer features')
        if 'encoders' in layer:
            require(layer['encoders']==[['AudioVolUp','AudioVolDown'],['MouseWheelDown','MouseWheelUp']]
                    and all('input_device' in p for p in parts),'Unsupported encoder actions')
        keys=re.sub(r',\s+',',',layer['keys'])
        layers.append([s.strip() for s in keys.splitlines() if s.strip()])
    desc=label,parts,mapping,layers
    _,rows,cols=check(desc)
    require([config['layout']['rows'],config['layout']['cols']]==[rows,cols],'Layout dimensions disagree')
    return desc
