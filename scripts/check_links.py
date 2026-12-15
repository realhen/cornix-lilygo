"""Pure decoder for the read-only receiver link snapshot. No HID access."""
import struct

STAGES = ("offline", "radio", "securing", "discovery", "subscribed", "ready", "retry")
ERRORS = ("none", "security", "discovery", "subscription", "setup timeout",
          "initial sync", "lost link", "storage")


def decode_links(reply):
    if len(reply) != 32 or reply[:6] != b"\x02\xf0CNB1":
        raise ValueError("Missing CNB1. Earlier builds cannot confirm encryption.")
    masks = tuple(reply[6:10])
    encrypted, saved, authenticated, ready = masks
    rows = [struct.unpack_from("<BBII", reply, i) for i in (12, 22)]
    if max(masks) > 3 or authenticated & ~encrypted or ready & ~(authenticated & saved):
        raise ValueError("Inconsistent security or readiness flags")
    for side, (stage, error, _, _) in enumerate(rows):
        if stage >= len(STAGES) or error >= len(ERRORS):
            raise ValueError("Unknown link stage or error")
        if (stage == 5) != bool(ready & (1 << side)):
            raise ValueError("Inconsistent readiness stage")
        if (stage in (3, 4, 5)) != bool(authenticated & (1 << side)):
            raise ValueError("Inconsistent authentication stage")
    return masks, tuple(reply[10:12]), rows


def both_secure(snapshot):
    return snapshot[0] == (3, 3, 3, 3)


def describe_links(snapshot):
    masks, usb, rows = snapshot
    yield f"USB write errors {usb[0]}, recovery attempts {usb[1]} (mod 256)"
    for side, (stage, error, count, age) in enumerate(rows):
        flags = ("encrypted", "enrolled", "authenticated", "ready")
        seen = ", ".join(f for f, mask in zip(flags, masks) if mask & (1 << side))
        last = "never" if age == 0xffffffff else f"{age} ms ago"
        yield (f"{('LEFT','RIGHT')[side]} {STAGES[stage]} [{seen}], "
               f"last failure {ERRORS[error]}, input events {count}, last input {last}")


def both_idle(timing):
    asleep, mask, rows = timing
    return (asleep == 1 and mask == 3 and len(rows) == 2 and
            any(all(row[3] == 1 and row[:3] == p for row in rows)
                for p in ((16, 200, 1500), (6, 99, 600), (16, 259, 1100))))
