"""Produce a public, address-free build tree. Run only in a clean release checkout."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import prepare

ROOT = prepare.ROOT


def version_constant(filename):
    version = list(map(int, (ROOT / 'installer' / filename).read_text().strip().split('.')))
    assert len(version) == 3 and bytes(version) != bytes(3)
    return f"pub const VERSION: [u8; 3] = [{','.join(map(str, version))}];\n"


def configure():
    tree = prepare.TARGET
    src = tree / "rmk/src"
    module = src / "cornix_commissioning.rs"
    lines = module.read_text().splitlines(keepends=True)
    assert lines[1].startswith('pub const RECEIVER') and lines[5].strip() == '];'
    module.write_text(lines[0]+''.join(lines[6:]))
    board = prepare.BOARD
    board.write_text(board.with_suffix('.toml.in').read_text().replace('@RECEIVER@', '[0,0,0,0,0,0]'))
    (src/'web_identity.rs').write_text((ROOT/'reference/web_identity.rs').read_text()
        + '#[cfg(feature = "split_usb_receiver")]\n' + version_constant('VERSION')
        + '#[cfg(not(feature = "split_usb_receiver"))]\n' + version_constant('HALF_VERSION'))
    table = ROOT/'firmware/receiver/partitions.csv'
    assert 'identity,' not in table.read_text()
    table.write_text(table.read_text().replace('battery, data,',
        'ota_0, app, ota_0, 0x310000, 0x300000,\n'
        'ota_1, app, ota_1, 0x610000, 0x300000,\n'
        'otadata, data, ota, 0x910000, 0x2000,\n'
        'identity, data, undefined, 0xE7F000, 0x1000,\nbattery, data,'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        prepare.prepare(Path(tmp).resolve(), args.archive)
    subprocess.run(['patch','-p1','-f','-F0','-s'], cwd=prepare.TARGET, check=True,
                   input=(ROOT/'reference/browser-release.patch').read_bytes())
    configure()
    import profiles
    profiles.receiver()
    profiles.half('cornix')
