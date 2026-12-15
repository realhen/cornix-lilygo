"""Read-only CNP1 diagnostics. No key data, device identifiers or settings writes."""
import struct


def describe_power(reply):
    if len(reply) != 32 or reply[:6] != b"\x02\xf0CNP1":
        raise ValueError("Receiver does not support CNP1 power diagnostics")
    result = []
    for side, pos in (("LEFT", 6), ("RIGHT", 19)):
        raw, filtered, level, flags, age, losses, detail, reason, elapsed = struct.unpack_from(
            "<HHBBB HBBH", reply, pos)
        if age == 255:
            valid = (raw, filtered, level, flags) == (0, 0, 255, 0)
            sample = "no power data"
        else:
            valid = 2500 <= raw <= 4600 and 2400 <= filtered <= 4700 and level <= 100 and flags <= 3
            sample = "stale power data" if age >= 95 else (
                f"{raw} mV raw, {filtered} mV filtered, ~{level}%, "
                f"USB {'present' if flags & 1 else 'absent'}, "
                f"charge pin {'active' if flags & 2 else 'inactive'}, report age {age} s")
        if not valid or detail >> 4 > 4 or (detail & 6) == 6:
            raise ValueError(f"Bad {side} power report")
        text = f"{side} {sample}, ready link losses {losses}"
        if losses:
            path = ("unknown", "controller", "GATT", "split manager", "security")[detail >> 4]
            transition = {0: "no nearby update", 2: "to sleep", 4: "to active"}[detail & 6]
            state = "sleep" if detail & 1 else "active"
            code = f"0x{reason:02x}" if reason else "unavailable"
            text += (f", last {'≥' if elapsed == 65535 else ''}{elapsed} s ago, {path}, "
                     f"reason {code}, {state}, {transition}" + (" pending" if detail & 8 else ""))
        result.append(text)
    return result
