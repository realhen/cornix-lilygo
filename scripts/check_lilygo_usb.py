"""Read-only macOS USB stability check. Never open a keyboard or serial port."""
import argparse
import re
import subprocess
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('stage', choices=['usb', 'receiver'])
parser.add_argument('--seconds', type=int, default=30)
args = parser.parse_args()
product, pid = ('ESP32 RMK USB Probe', 0x4644) if args.stage == 'usb' else ('ESP32 RMK Dongle', 0x4643)


def sample():
    tree = subprocess.check_output(['ioreg', '-p', 'IOUSB', '-w0'], text=True)
    entries = re.findall(re.escape(product) + r'@([a-fA-F0-9]+)\s+<class IOUSBHostDevice, id (0x[0-9a-f]+),', tree)
    if len(entries) != 1:
        raise SystemExit(f'Expected one {product}')
    output = subprocess.check_output(['hidutil', 'list'], text=True).split('Devices:')[-1].split('Services:')[0]
    devices = []
    for row in output.splitlines():
        fields = row.split()
        if len(fields) >= 7 and fields[0].lower() == '0x4c4b' and int(fields[1], 16) == pid and int(fields[2], 16) == int(entries[0][0], 16):
            devices.append((int(fields[3], 0), int(fields[4], 0), fields[5]))
    usages = [(page, usage) for page, usage, _ in devices]
    if usages.count((1, 6)) != 1:
        raise SystemExit(f'Expected one keyboard, saw {usages}')
    if args.stage == 'receiver' and usages.count((0xff60, 0x61)) != 1:
        raise SystemExit(f'Expected one Vial interface, saw {usages}')
    return entries[0], sorted(devices)


first = sample()
print(product, first, flush=True)
start = time.monotonic()
samples = 1
while time.monotonic() - start < args.seconds:
    time.sleep(1)
    if sample() != first:
        raise SystemExit('USB or HID registry IDs changed')
    samples += 1
print(f'{samples} matching samples over {time.monotonic() - start:.1f} seconds')
