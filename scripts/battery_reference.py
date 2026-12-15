"""Compare a dashboard history export with independent meter readings. No device access."""
import argparse
import csv
from statistics import median

SIDES = ("left", "right")


def compare(history, references):
    samples = {}
    for row in history:
        seq = int(row["sequence"])
        if seq in samples:
            raise ValueError("Duplicate history sequence")
        samples[seq] = row
    offsets = {side: [] for side in SIDES}
    seen = set()
    for ref in references:
        side, seq = ref["side"], int(ref["sequence"])
        voltage = int(ref["meter_mv"])
        if side not in SIDES or seq not in samples or (side, seq) in seen:
            raise ValueError("Unknown or duplicate reference")
        seen.add((side, seq))
        row = samples[seq]
        if row[side + "_usb"] != "0" or row[side + "_charging"] != "0":
            raise ValueError("Use battery-only samples with a connected half")
        raw = int(row[side + "_raw_mv"])
        if not (2500 <= voltage <= 4600 and 2500 <= raw <= 4600):
            raise ValueError("Voltage outside measurement range")
        offsets[side].append(voltage - raw)
    if not seen:
        raise ValueError("No reference measurements")
    return offsets


def report(side, values):
    if not values:
        return f"{side}: no reference"
    offset = round(median(values))
    spread = max(values) - min(values)
    summary = f"{side}: {len(values)} samples, median meter minus raw {offset:+d} mV, spread {spread} mV"
    # Conservative review gates, not claims about the ADC's accuracy.
    if len(values) < 3 or spread > 20 or abs(offset) > 100:
        return summary + " (insufficient or inconsistent evidence)"
    return summary + f" (review OFFSET_MV = {offset} for this board only)"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("history", type=argparse.FileType("r"))
    cli.add_argument("references", type=argparse.FileType("r"))
    args = cli.parse_args()
    try:
        data = compare(csv.DictReader(args.history), csv.DictReader(args.references))
    except (ValueError, KeyError, TypeError) as exc:
        cli.error(str(exc))
    for side, offsets in data.items():
        print(report(side, offsets))
