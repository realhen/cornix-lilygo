"""Operate only the physical matrix contacts. Both firmwares send their own ATT data."""

import asyncio
import json
import os
import shutil
from pathlib import Path

from .controller import Board

# Left A, left Shift + right Y, right J.
KEYS = [
    (0, 1, 1, 1),
    (0, 1, 1, 0),
    (0, 2, 0, 1),
    (1, 0, 5, 1),
    (1, 0, 5, 0),
    (0, 2, 0, 0),
    (1, 1, 4, 1),
    (1, 1, 4, 0),
]
WAKE = [(1, 1, 4, 1), (1, 1, 4, 0), (0, 1, 1, 1), (0, 1, 1, 0)]


def status(c):
    return dict(
        side=c.name,
        time_ms=c.now,
        acl_packets=c.acl,
        writes=c.ctrl.writes,
        notifications=c.notifications,
        ltk_replies=c.calls["sdc_hci_cmd_le_long_term_key_request_reply"],
        adv=c.advertised,
        gpio_irq=c.interrupts,
        adc=c.samples,
        key_events=c.key_events,
        slept=c.ctrl.slept,
        sleeping=c.ctrl.sleeping,
    )


async def firmware_halves(link):
    cpus = [Board(0), Board(1)]
    out = Path(os.environ["RUN"])
    for cpu in cpus:
        cpu.connect(link)
    sequence = KEYS
    index = 0
    due = None
    try:
        while True:
            for board in cpus:
                for _ in range(4):
                    board.step()
            now = cpus[0].now
            if all(c.ctrl.writes >= 4 for c in cpus) and due is None:
                due = now + 360
            if (
                index == 8
                and len(sequence) == 8
                and os.getenv("SLEEP_TEST")
                and (out / "asleep.json").exists()
                and all(c.ctrl.sleeping for c in cpus)
            ):
                sequence = KEYS + WAKE
                due = now + 550
            held = index == 3 and os.environ["CASE"] == "hold" and not (out / "held.json").exists()
            if due and not held and index < len(sequence) and now >= due:
                if index == 8:
                    shutil.copyfile(out / "panel.png", out / "sleep.png")
                side, r, c, down = sequence[index]
                print("SWITCH", cpus[side].name, r, c, down, flush=True)
                cpus[side].switch(r, c, down)
                index += 1
                due = now + 145
            if (
                os.environ["CASE"] == "wrong-key"
                and cpus[0].ctrl.writes >= 4
                and cpus[1].calls["sdc_hci_cmd_le_long_term_key_request_reply"]
            ):
                (out / "rejected").touch()
            if now % 200 == 0 or (due and abs(now - due) < 10):
                report = {"steps": index, "boards": [status(c) for c in cpus]}
                (out / "arm.tmp").write_text(json.dumps(report, indent=2))
                (out / "arm.tmp").replace(out / "arm.json")
            await asyncio.sleep(0.01)
    except Exception:
        for cpu in cpus:
            cpu.info()
        raise
