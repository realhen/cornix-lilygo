import binascii
import json
import lzma
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, "standard/scripts")
sys.path.insert(0, "upstream/tools")
from check_links import both_secure, decode_links
from check_timing import decode_timing
from cosim_tcp import main
from cosim_tcp.devices.usb_host import Stall, UsbHost

out = Path(os.environ["RUN"])
base = UsbHost.hid
SKIPS = int(os.environ.get("SLEEP_SKIPS", "99"))


def request(data):
    yield dict(endpoint=2, data=data.ljust(32, b"\0"), timeout_us=2_000_000)
    _, result, _ = yield dict(endpoint=0x83, length=32, timeout_us=2_000_000)
    assert len(result) == 32
    return result


def sleep_profile():
    before = yield from request(b"\x02\xf0CNS?")
    assert before[14:16] == b"S\x02"
    config = bytearray(before[14:28])
    config[2] = 2
    config[5] = 1
    config[6:] = struct.pack("<BHBBHB", 15, 49, 3, 50, SKIPS, 11)
    config += binascii.crc_hqx(config, 65535).to_bytes(2, "little")
    result = yield from request(b"\x03\xf0CNS!LINK" + config + before[28:30])
    assert result[7] == 0 and result[14:30] == config
    print("TEST profile saved in volatile emulator flash")


def wait_for_sleep(self):
    for i in range(40):
        yield dict(
            endpoint=2,
            data=b"\x02\xf0CNT?".ljust(32, b"\0"),
            timeout_us=2_000_000,
            at=self.bus.now + 2_000_000_000,
        )
        _, response, _ = yield dict(endpoint=0x83, length=32, timeout_us=2_000_000)
        asleep, mask, links = decode_timing(response)
        print("POLL sleep", i, asleep, mask, links[0][0], links[1][0])
        if asleep and mask == 3 and all(r[:4] == (40, SKIPS, 1100, 1) for r in links):
            yield from diagnostics("asleep")
            return
    raise AssertionError("dual sleep missing")


def display_check():
    before = yield from request(b"\x02\xf0CND?")
    assert before[5:8] == b"1\0\0"
    colors = bytes.fromhex("0802 2906 ffff fefc f80f ffe0 83af")
    crc = binascii.crc_hqx(colors, 65535).to_bytes(2, "little")
    save = b"\x03\xf0CND!P1" + colors + crc + before[22:24]
    bad = yield from request(save + b"\1")
    assert bad[6] == 1 and bad[8:24] == before[8:24]
    saved = yield from request(save)
    assert saved[5:8] == b"1\0\0" and saved[8:24] == colors + crc
    after = yield from request(b"\x02\xf0CND?")
    assert after[5:] == saved[5:]
    stale = yield from request(save)
    assert stale[6] == 4
    recent = yield from request(b"\x02\xf0CNH?" + bytes([255]) * 4)
    assert recent[5:7] == b"1\0", recent.hex()
    assert binascii.crc_hqx(recent[12:30], 65535) == int.from_bytes(recent[30:], "little")
    assert recent[24] <= 100 and recent[29] <= 100
    return {"colors": colors.hex(), "first": recent[12:].hex()}


def diagnostics(name="status"):
    vial = yield from request(b"\xfe\x00")
    version = int.from_bytes(vial[:4], "little")
    print("VIAL version", version)
    snapshots = {"vial": version}
    versions = yield from request(b"\x02\xf0CNV?")
    if versions[2:6] == b"CNV1":
        snapshots["firmware"] = list(versions[6:15])
        snapshots["keyboard"] = versions[15:24].decode("ascii").strip()
    for cmd in ("CNS", "CNB", "CNT", "CNX"):
        packet = yield from request(b"\x02\xf0" + cmd.encode() + b"?")
        assert packet[2:6] == (cmd + "1").encode()
        if cmd == "CNB":
            snapshots.update(secure=both_secure(decode_links(packet)), masks=list(packet[6:10]))
        if cmd == "CNT":
            snapshots["timing"] = decode_timing(packet)
        if cmd == "CNS":
            snapshots.update(batteries=list(packet[11:13]), minutes=packet[6])
        if cmd == "CNX":
            snapshots.update(events=packet[25], reports=packet[26])
    from check_power import describe_power

    snapshots["power"] = list(describe_power((yield from request(b"\x02\xf0CNP?"))))
    if name == "status":
        size = int.from_bytes((yield from request(b"\xfe\x01"))[:4], "little")
        assert 0 < size <= 16384
        chunks = []
        for page in range((size + 31) // 32):
            chunks.append((yield from request(b"\xfe\x02" + page.to_bytes(2, "little"))))
        actual = json.loads(lzma.decompress(b"".join(chunks)[:size], memlimit=32 << 20))
        root = Path("standard")
        profiles = root / ".upstream/defaults.json"
        if profiles.exists():
            definition, codes = json.loads(profiles.read_text())[str(vial[11])]
            assert actual == definition and actual["name"] == os.environ["KEYBOARD"]
            snapshots["vial_model"] = actual["name"]
            if codes:
                if os.environ["CASE"] == "readback":
                    codes[19], codes[900] = 5, 0
                    snapshots["edits_restored"] = True
                for start in range(0, 900, 14):
                    count = min(14, 900-start)
                    cmd = struct.pack(">BHB", 0x12, 2*start, 2*count)
                    reply = yield from request(cmd)
                    got = list(struct.unpack_from(f">{count}H", reply, 4))
                    assert got == codes[start:start+count], (start, got, codes[start:start+count])
                for index in range(20):
                    reply = yield from request(bytes([0xfe,3,index//2,index%2]))
                    expected = codes[900+index*2:902+index*2]
                    assert list(struct.unpack_from(">HH", reply)) == expected[::-1], (index,reply[:4],expected)
                if os.environ["CASE"] == "persist":
                    yield from request(bytes([5,0,2,1,0,5]))
                    yield from request(bytes([0xfe,4,0,0,1,0,0]))
                    assert (yield from request(bytes([4,0,2,1])))[4:6] == bytes([0,5])
                if os.environ["CASE"] == "layers":
                    # Edit only the private emulated flash. A is at (2,1).
                    assert codes[19] == 4
                    yield from request(bytes([5,0,2,1,0,5]))
                    assert (yield from request(bytes([4,0,2,1])))[4:6] == bytes([0,5])
                    yield from request(bytes([0x13,0,38,2,0,4]))
                    assert (yield from request(bytes([4,0,2,1])))[4:6] == bytes([0,4])
                    for code in [0, codes[900]]:
                        yield from request(bytes([0xfe,4,0,0,1,0,code]))
                        assert (yield from request(bytes([0xfe,3,0,0])))[:4] == bytes([0,codes[901],0,code])
                    snapshots["vial_edits"] = True
                snapshots["keymap_cells"] = 900
                snapshots["encoder_directions"] = 40
        else:
            assert actual == json.loads((root / "firmware/receiver/vial.json").read_text())
        if os.environ["CASE"] == "matrix":
            # Give every physical switch a unique, ordinary HID key via Vial.
            # No host input is injected. Only this run's volatile flash changes.
            keys = [k for row in actual["layouts"]["keymap"] for k in row
                    if isinstance(k,str) and "\n" not in k]
            assert len(keys) == len(set(keys)) == len(json.loads(os.environ["CONTACTS"]))
            if actual["name"] == "CORNIX LP":
                # Its KLE rows follow column stagger rather than scan order.
                lookup = json.loads((root/".upstream/cornix_order.json").read_text())
                assert sorted(keys) == sorted(lookup)
                keys = lookup
            for i,k in enumerate(keys):
                r,c = map(int,k.split(','))
                yield from request(bytes([5,0,r,c,0,i+4]))
                assert (yield from request(bytes([4,0,r,c])))[4:6] == bytes([0,i+4])
            (out/"remapped").touch()
        snapshots.update(definition_bytes=size, definition_matches=True)
        if os.environ["CASE"] == "display":
            snapshots["display"] = yield from display_check()
    print("USB READBACK", snapshots, flush=True)
    (out / (name + ".json")).write_text(json.dumps(snapshots, indent=2))


def hid(self, i, inn):
    if i["number"] == 1:
        yield from base(self, i, inn)
        return
    try:
        yield self.control(0x21, 0x0A, 0, i["number"])
    except Stall:
        pass
    if i["number"] == 2:
        if os.environ["CASE"] in ("hold", "sleep"):
            yield from sleep_profile()
        yield from diagnostics("initial")
        return
    reports = []
    while True:
        _, data, _ = yield dict(endpoint=inn["addr"], length=inn["mps"])
        print("USB KEY", data.hex(), flush=True)
        reports.append(data.hex())
        (out / "keys.json").write_text(json.dumps(reports, indent=2))
        if len(reports) == 3 and os.environ["CASE"] == "hold":
            # Schedule on the ESP timebase. Host wall time varies by machine.
            for _ in range(31):
                yield dict(
                    endpoint=2,
                    data=b"\x02\xf0CNT?".ljust(32, b"\0"),
                    timeout_us=2_000_000,
                    at=self.bus.now + 2_000_000_000,
                )
                _, reply, _ = yield dict(endpoint=0x83, length=32, timeout_us=2_000_000)
                asleep, mask, links = decode_timing(reply)
                assert not asleep and mask == 3 and all(r[:4] == (12, 49, 300, 1) for r in links)
            yield from diagnostics("held")
        if len(reports) == 8:
            yield from diagnostics()
            if os.getenv("SLEEP_TEST"):
                self.spawn(wait_for_sleep(self))
        if os.environ["CASE"] == "matrix":
            if len(reports) == 8+2*len(json.loads(os.environ["CONTACTS"])):
                yield from diagnostics("matrix")
            continue
        if len(reports) == 12:
            yield dict(
                endpoint=2,
                data=b"\x02\xf0CNT?".ljust(32, b"\0"),
                timeout_us=2_000_000,
                at=self.bus.now + 1_000_000_000,
            )
            yield dict(endpoint=0x83, length=32, timeout_us=2_000_000)
            yield from diagnostics("awake")


UsbHost.hid = hid
main()
