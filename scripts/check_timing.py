"""Decode the read-only CNT1/CNX1 pair. No USB or HID dependency here."""
import struct

PHASES = ("offline", "confirmed", "pending", "retry", "exhausted")
ACTIVE = (6, 30, 600)  # 1.25 ms, events, 10 ms


def decode_timing(reply):
    if len(reply) != 32 or reply[:6] != b"\x02\xf0CNT1":
        raise ValueError("No CNT1 timing feedback. Earlier receiver builds only report requests.")
    if reply[6] > 1 or reply[7] > 3:
        raise ValueError("Invalid sleep or subscription mask")
    records = [struct.unpack_from("<3H6B", reply, i) for i in (8, 20)]
    if any(r[3] >= len(PHASES) for r in records):
        raise ValueError("Invalid timing phase")
    return reply[6], reply[7], records


def both_active(snapshot):
    asleep, ready, records = snapshot
    return (asleep == 0 and ready == 3 and len(records) == 2
            and any(all(r[:3] == p and r[3] == 1 for r in records)
                    for p in (ACTIVE, (6, 99, 600), (12, 30, 600))))


def describe(snapshot):
    asleep, ready, records = snapshot
    yield f"Receiver sleep {asleep}, subscribed {('none', 'left', 'right', 'both')[ready]}"
    for side, row in zip(("LEFT", "RIGHT"), records):
        interval, latency, timeout, phase, attempts, total, updates, errors, code = row
        if phase == 0:
            yield f"{side} offline"
            continue
        yield (f"{side} {PHASES[phase]}, interval {interval * 1.25:g} ms, "
               f"latency {latency} events, supervision {timeout * 10} ms, "
               f"attempts {attempts}, requests {total}, completions {updates}, "
               f"errors {errors}, last error 0x{code:02x}")



def decode_profile(s):
    """Return active and idle tuples in HCI units after checking the flash record."""
    import binascii
    if s[13] != 3 or len(s) != 32 or s[14:16] != bytes([83, 2]) or s[16] > 2 or any(s[30:]) or (
        binascii.crc_hqx(s[14:28], 65535) != int.from_bytes(s[28:30], 'little')
        or not all(1 <= n <= 60 for n in s[17:20]) or s[6] != s[17+s[16]]
    ):
        raise ValueError("Invalid profile record")
    custom = []
    for offset, limit in [(20, 30), (24, 200)]:
        ms, skips, sec = struct.unpack_from('<BHB', s, offset)
        gap = ms * (skips + 1)
        if not (15 <= ms <= limit and ms % 5 == 0 and skips <= 499 and 2 <= sec <= 12
                and gap <= 5200 and gap*2 < sec*1000):
            raise ValueError("Invalid Bluetooth parameters")
        custom.append((ms*4//5, skips, sec*100))
    return (((12,49,300),)*2, ((12,30,1000),(160,25,1100)),tuple(custom))[s[16]]
