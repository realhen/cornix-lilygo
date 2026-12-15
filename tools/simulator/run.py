"""Test packaged keyboard firmware with a simulated ESP32-S3 receiver."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = {"persist": 75, "matrix": 420, "layers": 180, "update": 65, "fallback": 65, "trial": 65, "display": 180, "typing": 120, "quick": 720, "sleep": 720, "hold": 720, "wrong-key": 120}
RELEASE = "0000000000000000"
SHIFT = "0200000000000000"
A = "0000040000000000"
SHIFT_Y = "02001c0000000000"
J = "00000d0000000000"
SEQUENCE = [A, RELEASE, SHIFT, SHIFT_Y, SHIFT, RELEASE, J, RELEASE]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


# Reference pixels from the SPI output on the standard Cornix build. Ignore only
# the live countdown at bottom right. The pinned esp-emu writer emits one IDAT
# chunk with unfiltered RGB8 rows, so no external PNG decoder is needed.
def visible_pixels(path):
    png = path.read_bytes()
    require(
        png[12:24] == b"IHDR\0\0\0\xa0\0\0\0P" and png[37:41] == b"IDAT",
        "Expected the 160x80 co-simulation PNG",
    )
    pixels = zlib.decompress(png[41:-16])
    require(len(pixels) == 481 * 80 and not any(pixels[::481]), "Unexpected LCD scanline format")
    visible = b"".join(
        pixels[y * 481 + 1 : y * 481 + 1 + (160 if y < 64 else 85) * 3] for y in range(80)
    )
    return visible


def check_display(path, asleep, model):
    pixels = bytearray(visible_pixels(path))
    # Check every title pixel against the font, then normalize the header
    # so the full-frame golden also checks the rest of each board's display.
    font = (HERE.parents[1]/"firmware/receiver/src/glyphs.rs").read_text()
    glyphs = {ch: list(map(int, bits.split(","))) for ch,bits in
              re.findall(r"b'([A-Z0-9])' => \[([0-9, ]+)\]",font)}
    glyphs[" "] = [0]*7
    def title(text, y):
        return b"".join(bytes.fromhex("63efff" if glyphs[ch][y] & bit else "000408")
                        for ch in text.ljust(9) for bit in (16,8,4,2,1,0))
    for y in range(7):
        start = ((6+y)*160+8)*3
        require(pixels[start:start+162] == title(model,y), "Wrong LCD title for "+model)
        if model != "CORNIX LP":
            pixels[start:start+162] = title("LILY58",y)
    digest = hashlib.sha256(pixels).hexdigest()
    expected = (
        "1efd039bb7c36fde9e125581cc8913ae669b6ce00f75f35077f2a7e504a8278a"
        if asleep
        else "b8af68b64c1a4a329f824b49ee08d1531d98254d7de4372d4497e88ef2fe6caa"
    )
    if model != "CORNIX LP":
        expected = ("4a08c54f7e533568ea984be34d613106f70774572fbda9ddd37667262f698f2b" if asleep else
                    "b588deecf39bffe458a3c9d31eb024e17d2e0b9c692dd027a051329eb3cfa6be")
    require(digest == expected, f"Review changed LCD pixels in {path.name} ({digest})")


def check(out, case, log, skips=99):
    def load(name):
        return json.loads((out / (name + ".json")).read_text())

    require(
        "Booting from real ROM reset vector" in log and "application ELF #1 is its build" in log,
        "Missing ROM reset or selected ELF",
    )
    require(
        "Sleep manager started" in log and "HCI HCI_RESET_COMMAND" in log, "Missing RMK startup"
    )
    usb = (out / "usb.log").read_text()
    require(
        "Traceback" not in usb and "timeout" not in usb and "configuration 1 set" in usb,
        "USB host failure",
    )
    require(
        "usb: 4c4b:4643 'realhen' 'ESP32 RMK Dongle'," in usb,
        "Unexpected receiver USB identity",
    )
    require(load("initial")["vial"] == 6, "Missing Vial v6")
    arm = load("arm")
    require(log.count("verified UF2 against release manifest and ELF") == 2, "No firmware evidence")
    left, right = arm["boards"]
    require([left["side"], right["side"]] == ["left", "right"], "Missing ARM board")
    for board in [left, right]:
        require(
            board["adc"] and board["adv"] and board["ltk_replies"], "Missing ARM startup or LTK"
        )
    if case == "wrong-key":
        require(
            "MIC Failure" in log and "Injected wrong right LTK" in log, "No controller rejection"
        )
        require(
            left["writes"] >= 4 and not right["writes"] and not right["notifications"],
            "Bad key allowed GATT setup or good half did not sync",
        )
        require(not (out / "keys.json").exists(), "Unexpected typing during rejection")
        return "Rejected the incorrect right key. Only the left GATT link synchronized."

    expected = SEQUENCE + ([J, RELEASE, A, RELEASE] if case == "sleep" else [])
    if case == "readback":
        require(load("status").get("edits_restored"), "Missing persisted Vial edits")
        expected = ["0000050000000000", *expected[1:]]
    if case == "matrix":
        positions = load("contacts")
        require(len(positions) == len({tuple(p) for p in positions}), "Duplicate contact")
        for i in range(len(positions)):
            expected.extend([bytes([0,0,4+i,0,0,0,0,0]).hex(), RELEASE])
        require(load("matrix")["events"] == len(expected), "Lost or extra matrix event")
    if case == "layers":
        # Lower+Y, Raise+Q, Lower+Space+Y, plain A after releasing both.
        expected = ["0000400000000000", RELEASE, "00001e0000000000", RELEASE,
                    "00003f0000000000", RELEASE, A, RELEASE]
        require(load("status").get("vial_edits"), "Missing key and encoder remap checks")
    require(load("keys") == expected, "Unexpected USB keyboard reports")
    require(arm["steps"] == (16 if case=="layers" else len(expected)), "Incomplete matrix sequence")
    lab = out.parents[1]
    installer = lab / "standard" / "installer"
    vddh = keyboard(lab) != "CORNIX LP"
    if (lab / "standard/.upstream/rmk/rmk/src/web_identity.rs").is_file():
        receiver = list(map(int, (installer / "VERSION").read_text().strip().split(".")))
        half = list(map(int, (installer / "HALF_VERSION").read_text().strip().split(".")))
        if (lab / "legacy-halves").is_file():
            half = [0, 0, 0]
        require(load("status").get("firmware") == receiver + half * 2, "Unexpected firmware versions")
    if case == "display":
        require(load("status")["display"]["first"], "Missing history readback")
        main = visible_pixels(out / "palette.png")
        battery = visible_pixels(out / "battery.png")
        require(main == visible_pixels(out / "panel.png"), "Second tap failed to restore status")
        require(main != battery and main[:3] == battery[:3], "Missing battery page or lost palette")
        require(hashlib.sha256(main).hexdigest() ==
                "047e5b11b7af441a2517f579b9ad2c832c7544b7c2c11369272181b932f4c873",
                "Custom palette does not match the reviewed status screen")
        require(hashlib.sha256(battery).hexdigest() ==
                "192bf5ccba2ef8f4438ad94f8bec60e541864b2349bcd089184092df3f99f180",
                "Battery screen does not match the reviewed voltages and first samples")
    else:
        check_display(out / "panel.png", False, keyboard(lab))
    if case == "sleep":
        check_display(out / "sleep.png", True, keyboard(lab))
    for board in [left, right]:
        require(
            board["gpio_irq"] and board["key_events"] == ((10 if board is left else 6) if case=="layers" else len(expected)//2),
            "Missing Nordic ATT key notifications",
        )
        require(
            board["slept"] == (case == "sleep") and not board["sleeping"],
            "Unexpected peripheral sleep state transitions",
        )
    stages = {"status": 16 if case=="layers" else 8}
    if case == "sleep":
        stages.update(asleep=8, awake=12)
    if case == "hold":
        stages.update(held=3)
    for stage, count in stages.items():
        record = load(stage)
        if (installer.parent/".upstream/catalog.json").exists():
            require(record["keyboard"] == keyboard(lab), "Wrong connected keyboard name")
        require(
            record["vial"] == 6 and record["secure"] and record["masks"] == [3] * 4,
            "Incomplete links",
        )
        require(record["batteries"] == ([86, 84] if vddh else [86, 85]), "Unexpected firmware battery conversion")
        require(
            ("4055 mV raw" if vddh else "4056 mV raw") in record["power"][0]
            and ("4040 mV raw" if vddh else "4043 mV raw") in record["power"][1]
            and all("ready link losses 0" in text for text in record["power"]),
            "Missing ADC measurements or lost link",
        )
        require(record["events"] == count and record["reports"] == (8 if case=="layers" else count), "Counts differ")
        asleep, mask, links = record["timing"]
        require(asleep == int(stage == "asleep") and mask == 3, "Bad sleep state")
        timing = [40, skips, 1100, 1] if asleep else [12, 49, 300, 1]
        require(
            len(links) == 2 and all(link[:4] == timing for link in links), "Unconfirmed link timing"
        )
        if case in ("sleep", "hold"):
            require(record["minutes"] == 1, "Test timer did not persist")
        if stage == "status":
            require(record["definition_matches"], "Wrong Vial definition")
    message = f"Vial v6, both virtual links secured, exact match for {len(expected)} HID reports."
    if case == "sleep":
        message += f" Both links 15 -> 50 -> 15 ms with {skips} idle skips."
    if case == "hold":
        message += " Left Shift held through the idle deadline, right Y stayed shifted."
    return message


def keyboard(lab):
    import tomllib
    config = tomllib.loads((lab / "standard/firmware/peripherals/keyboard.toml").read_text())
    return config["keyboard"]["name"].upper()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("lab", type=Path)
    cli.add_argument("case", choices=CASES)
    args = cli.parse_args()
    case = "sleep" if args.case == "quick" else args.case
    skips = 19 if args.case == "quick" else 99
    lab = args.lab.resolve()
    os.umask(0o077)
    runs = lab / "runs"
    runs.mkdir(exist_ok=True)
    out = runs / (args.case + "-" + str(time.time_ns()))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONOPTIMIZE", "PYTHONPATH", "EMU_LOG", "DELAY", "SLEEP_TEST", "TRACE_ARM")
    }
    env["KEYBOARD"] = keyboard(lab)
    if case == "persist":
        require(env["KEYBOARD"]=="LILY58", "This scenario expects Lily58")
        env["SAVED_FLASH"] = str(out / "settings.bin")
    if case == "matrix":
        import tomllib
        half = tomllib.loads((lab / "standard/firmware/peripherals/keyboard.toml").read_text())
        sides = half["split"]["peripheral"]
        contacts = []
        for row,col in re.findall(r"\((\d+),(\d+)\)",half["layout"]["map"]):
            for side, part in enumerate(sides):
                y, x = int(row)-part["row_offset"], int(col)-part["col_offset"]
                if 0 <= y < part["rows"] and 0 <= x < part["cols"]:
                    contacts.append([side, y, x])
        env["CONTACTS"] = json.dumps(contacts)
    env.update(SLEEP_SKIPS=str(skips), RUN=str(out), CASE=case, DURATION=str(CASES[case]))
    if case == "sleep":
        env["SLEEP_TEST"] = "1"
    log = out.with_suffix(".log")
    print("Private test files in", out, flush=True)
    with log.open("xb") as fp:
        subprocess.run(
            [sys.executable, "-u", HERE / "harness.py"],
            cwd=lab,
            env=env,
            stdout=fp,
            stderr=subprocess.STDOUT,
            check=True,
        )
    if case in ("trial", "fallback", "update"):
        require((out / "confirmed").exists(), "Trial was not confirmed")
    result = check(out, case, log.read_text(errors="replace"), skips)
    (out / "result.txt").write_text(result + "\n")
    print(result)
    if case == "persist":
        second = runs / ("readback-" + str(time.time_ns()))
        env.update(CASE="readback", RUN=str(second))
        log = second.with_suffix(".log")
        with log.open("xb") as fp:
            subprocess.run([sys.executable, "-u", HERE / "harness.py"], cwd=lab,
                           env=env, stdout=fp, stderr=subprocess.STDOUT, check=True)
        result = check(second, "readback", log.read_text(errors="replace"))
        (second / "result.txt").write_text(result + "\n")
        print("Cold boot with the saved key and encoder. " + result)


if __name__ == "__main__":
    main()
