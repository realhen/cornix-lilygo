"""Check the receiver's Vial definition, uptime and optional link counters. Requires hidapi."""
import argparse
import json
import lzma
from pathlib import Path
import struct
import subprocess
import time

import hid


def check(condition, reason):
    if not condition:
        raise SystemExit(reason)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--split', action='store_true', help='Read aggregate counters on the native split build')
parser.add_argument('--timing', action='store_true', help='Read actual per-link CNT1 parameters')
parser.add_argument('--power', action='store_true', help='Read raw voltage, supply, age and last established link losses')
parser.add_argument('--links', action='store_true', help='Read per-side security and input counters')
parser.add_argument('--require-secure', action='store_true', help='Require two enrolled, authenticated and input-ready links')
profile = parser.add_mutually_exclusive_group()
profile.add_argument('--require-idle', action='store_true', help='Require both confirmed USB-host idle profiles')
profile.add_argument('--require-active', action='store_true', help='Require both active profiles and subscriptions')
parser.add_argument('--settings', action='store_true', help='Read idle timeout, remaining time and battery levels')
args = parser.parse_args()
tree = subprocess.check_output(['ioreg', '-p', 'IOUSB', '-w0'], text=True)
check(tree.count('ESP32 RMK Dongle@') == 1, 'Expected exactly one ESP32 RMK Dongle')
matches = [d for d in hid.enumerate(0x4c4b, 0x4643)
           if d['product_string'] == 'ESP32 RMK Dongle'
           and d['usage_page'] == 0xff60 and d['usage'] == 0x61]
check(len(matches) == 1, 'Expected one receiver Vial interface')
dev = hid.device()
dev.open_path(matches[0]['path'])


def get(command, page=0):
    # RMK rmk-types/src/protocol/vial.rs and the read-only Cornix status extension.
    check(command in (b'\xfe\x00', b'\xfe\x01', b'\xfe\x02', b'\x02\x01', b'\x02\xf0CNX?', b'\x02\xf0CNT?', b'\x02\xf0CNB?', b'\x02\xf0CNS?', b'\x02\xf0CNP?'), 'unexpected command')
    request = (command + page.to_bytes(2, 'little')).ljust(32, b'\0')
    check(dev.write(b'\0' + request) >= 32, 'short request')
    response = bytes(dev.read(32, 1500))
    check(len(response) == 32, 'missing response')
    return response


def uptime():
    reply = get(b'\x02\x01')
    check(reply[:2] == b'\x02\x01', 'unexpected VIA reply')
    return int.from_bytes(reply[2:6], 'big')


try:
    reply = get(b'\xfe\x00')
    check(int.from_bytes(reply[:4], 'little') == 6, 'unexpected Vial protocol')
    check(reply[4:12] == bytes.fromhex('b9bc09b29d374cea'), 'unexpected keyboard ID')
    before = uptime()
    size = int.from_bytes(get(b'\xfe\x01')[:4], 'little')
    check(0 < size <= 16384, 'unexpected definition size')
    compressed = b''.join(get(b'\xfe\x02', i) for i in range((size + 31) // 32))[:size]
    definition = json.loads(lzma.decompress(compressed, memlimit=32 << 20))
    check(definition == json.loads(Path('firmware/receiver/vial.json').read_text()), 'definition mismatch')
    time.sleep(2)
    after = uptime()
    check(after >= before + 1900, 'uptime did not advance')
    print(f'Vial v6 ID and {size}-byte definition matched. Uptime {before} -> {after} ms.')
    if args.settings or args.require_idle or args.require_active:
        s = get(b'\x02\xf0CNS?')
        # Legacy RMK echoes unknown read requests. Only fall back on an exact echo.
        args.settings = args.settings or s != b'\x02\xf0CNS?'.ljust(32, b'\0')
    if args.settings:
        check(s[:6] == b'\x02\xf0CNS1' and s[7] == 0 and 1 <= s[6] <= 60 and s[13] in (1, 2, 3), 'Missing idle setting')
        seconds = int.from_bytes(s[8:10], 'little')
        check(s[10] <= 1 and seconds <= 60*s[6] and (not s[10] or seconds == 0)
              and all(n <= 100 or n == 255 for n in s[11:13]), 'Invalid timer or battery response')
        policy = "fixed interval" if s[13] == 1 else "balanced 15/20 ms"
        if s[13] == 3:
            from check_timing import decode_profile
            try:
                profiles = decode_profile(s)
            except ValueError as error:
                raise SystemExit(str(error))
            policy = ("Recommended", "Factory-style", "Custom")[s[16]]
            for state, (it, skips, to) in zip(("Active","Sleep"),profiles):
                print(f"{policy} {state} · {it*1.25:g} ms, {skips} skips, {to/100:g} s timeout")
        print(f'Sleep after {s[6]} min, {seconds} s remaining, '
              f'asleep {s[10]}, batteries {list(s[11:13])} (255 = unknown), {policy}')
    if args.split:
        status = get(b'\x02\xf0CNX?')
        check(status[:6] == b'\x02\xf0CNX1', 'Receiver lacks the CNX1 status extension')
        polls, scans, button, window, saved, links, ready, asleep, idle, ms = struct.unpack_from('<II7BI', status, 6)
        links_mask = links
        sides = ('none', 'left', 'right', 'both')
        check(max(saved, links, ready, idle) < 4, 'Unexpected side mask')
        print(f'{ms} ms, button {button}, enrollment {window}s, saved {sides[saved]}, '
              f'linked {sides[links]}, subscribed {sides[ready]}, sleep {asleep}, '
              f'idle timing flags for {sides[idle]}')
        # Totals wrap every 256. A layer action or knob turn need not send a keyboard report.
        print(f'Input events {status[25]}, keyboard reports {status[26]}, disconnects {status[27]}, '
              f'last reason {status[28]}, decode errors {status[29]}')
    if args.power:
        from check_power import describe_power
        try:
            for line in describe_power(get(b'\x02\xf0CNP?')):
                print(line)
        except ValueError as error:
            raise SystemExit(str(error))
    if args.links or args.require_secure:
        from check_links import both_secure, decode_links, describe_links
        try:
            links = decode_links(get(b'\x02\xf0CNB?'))
        except ValueError as error:
            raise SystemExit(str(error))
        for line in describe_links(links):
            print(line)
        if args.require_secure:
            check(both_secure(links), 'Both secure sessions are not confirmed')
    if args.timing or args.require_active or args.require_idle:
        from check_timing import both_active, decode_timing, describe
        try:
            snapshot = decode_timing(get(b'\x02\xf0CNT?'))
        except ValueError as error:
            raise SystemExit(str(error))
        for line in describe(snapshot):
            print(line)
        if args.settings and (args.require_idle or args.require_active):
            expected = (6, 99, 600) if s[13] == 1 else ((16, 259, 1100) if s[10] else (12, 30, 600))
            expected_mask = 3 if s[13] == 2 and s[10] else 0
            if s[13] == 3:
                expected = profiles[s[10]]
                expected_mask = 3 if s[10] and profiles[0] != profiles[1] else 0
            check(s[10] == snapshot[0] and all(row[:3] == expected for row in snapshot[2]),
                  'Timing does not match the receiver policy and sleep state on both halves')
            if args.split:
                check(asleep == snapshot[0] and idle == expected_mask and ready == snapshot[1] and links_mask == 3,
                      'Receiver status changed during timing check')
        if args.settings and s[13] == 3 and (args.require_active or args.require_idle):
            check(snapshot[0] == int(args.require_idle) and snapshot[1] == 3 and
                  all(row[3] == 1 for row in snapshot[2]), "Both links must confirm the selected profile")
            print("Both links confirm the selected profile")
        elif args.require_idle:
            from check_links import both_idle
            check(both_idle(snapshot), 'Both USB-host idle profiles are not confirmed')
            print('Both idle profiles confirmed')
        elif args.require_active:
            check(both_active(snapshot), 'Both active profiles are not confirmed')
            print('Both active profiles confirmed')
finally:
    dev.close()
