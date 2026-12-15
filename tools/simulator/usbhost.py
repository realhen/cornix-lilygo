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
    config[6:] = struct.pack("<BHBBHB", 15, 49, 3, 50, 99, 11)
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
        if asleep and mask == 3 and all(r[:4] == (40, 99, 1100, 1) for r in links):
            yield from diagnostics("asleep")
            return
    raise AssertionError("dual sleep missing")


def diagnostics(name="status"):
    vial = yield from request(b"\xfe\x00")
    version = int.from_bytes(vial[:4], "little")
    print("VIAL version", version)
    snapshots = {"vial": version}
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
        assert actual == json.loads((root / "firmware/receiver/vial.json").read_text())
        snapshots.update(definition_bytes=size, definition_matches=True)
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
