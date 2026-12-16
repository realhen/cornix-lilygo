"""Operate only the physical matrix contacts. Both firmwares send their own ATT data."""

import asyncio
import json
import os
import shutil
from pathlib import Path

from .controller import Board

# Physical A, Shift, Y and J contacts. These fixtures are independent of
# the generated logical maps. Right contacts reflect the scan pin ordering.
def contacts(model):
    if model == "CORNIX LP":
        return (1,1), (2,0), (0,5), (1,4)
    if model == "LOTUS58":
        return (2,1), (2,0), (1,0), (2,1)
    if model == "JORNE":
        return (1,1), (3,4), (0,0), (1,1)
    if model in ("LILY58", "A LILY58", "IRIS", "SOFLE"):
        return (2,1), (3,0), (1,0), (2,1)
    if model == "HELIX":
        return (2,1), (3,0), (1,1), (2,2)
    if model == "KYRIA":
        return (1,1), (2,0), (0,2), (1,3)
    if model in ("CORNE", "A CORNE"):
        return (1,1), (2,0), (0,0), (1,1)
    if model in ("CORNE 5", "SWEEP"):
        return (1,int(model=="CORNE 5")), (1,int(model=="CORNE 5")), (0,0), (1,1)
    raise ValueError("Missing physical scan fixture for " + model)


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
    a, shift, y, j = contacts(os.environ["KEYBOARD"])
    sequence = [(0,*a,1), (0,*a,0), (0,*shift,1), (1,*y,1),
                (1,*y,0), (0,*shift,0), (1,*j,1), (1,*j,0)]
    wake = sequence[-2:] + sequence[:2]
    if os.environ["CASE"] == "layers":
        assert os.environ["KEYBOARD"] == "LILY58"
        # Physical thumb and letter switches, independent of profile generation.
        lower, raise_key, space = (0,4,3), (1,4,2), (0,4,4)
        sequence = []
        for chord in [(lower,(1,1,0)), (raise_key,(0,1,1)), (lower,space,(1,1,0)), ((0,2,1),)]:
            sequence += [(*pos,1) for pos in chord] + [(*pos,0) for pos in reversed(chord)]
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
                sequence = sequence + wake
                due = now + 550
            if index == len(sequence) == 8 and (out / "remapped").exists():
                switches = json.loads(os.environ["CONTACTS"])
                (out / "contacts.json").write_text(json.dumps(switches))
                sequence.extend((*point,down) for point in switches for down in (1,0))
                due = now + 200
            held = index == 3 and os.environ["CASE"] == "hold" and not (out / "held.json").exists()
            if due and not held and index < len(sequence) and now >= due:
                if index == 8 and os.getenv("SLEEP_TEST"):
                    shutil.copyfile(out / "panel.png", out / "sleep.png")
                side, r, c, down = sequence[index]
                print("SWITCH", cpus[side].name, r, c, down, flush=True)
                cpus[side].switch(r, c, down)
                index += 1
                # Allow tap-hold resolution before the opposite hand types.
                mod_tap = os.environ["KEYBOARD"] in ("SWEEP", "CORNE 5", "JORNE")
                due = now + (420 if mod_tap and index in (2, 3) else 50 if index>8 and os.environ["CASE"]=="matrix" else 145)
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
