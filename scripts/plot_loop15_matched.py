#!/usr/bin/env python3
"""Plot the complete paired Loop 15 cell CSV, without inferring other evidence."""

import argparse
import csv
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize, TwoSlopeNorm
import numpy as np


COLUMNS = (
    "date", "minute", "zone", "off_pending", "p3_pending", "off_idle",
    "p3_idle", "off_deficit", "p3_deficit", "delta_deficit",
)
ZONES = tuple(f"{letter}{number}" for letter in "ABC" for number in range(1, 4))
MINUTES = tuple(range(420, 1351, 5))
NUMERIC_COLUMNS = COLUMNS[3:]


def integer(text, field, line):
    """Read an integer-valued count without silently rounding or accepting NaN."""
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"line {line}: invalid {field}: {text!r}") from None
    if (not value.is_finite() or value != value.to_integral_value()
            or abs(value) > Decimal("1e300")):
        raise ValueError(f"line {line}: {field} must be a finite integer: {text!r}")
    return int(value)


def read_audit(path):
    """Read the summarizer's audit and enforce its schema and scheduled dates."""
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"pooled.json: duplicate key {key!r}")
            result[key] = value
        return result

    with path.open("r", encoding="utf-8") as source:
        audit = json.load(source, object_pairs_hook=unique_object)
    if not isinstance(audit, dict) or not {"dates", "verdict", "cells_sha256"} <= set(audit):
        raise ValueError("pooled.json must contain dates, verdict, and cells_sha256")
    date_texts = audit["dates"]
    if not isinstance(date_texts, list) or not date_texts:
        raise ValueError("pooled.json dates must be a nonempty list of ISO dates")
    dates = []
    for text in date_texts:
        if not isinstance(text, str):
            raise ValueError("pooled.json dates must be ISO date strings")
        try:
            day = dt.date.fromisoformat(text)
        except ValueError:
            raise ValueError(f"pooled.json: invalid ISO date: {text!r}") from None
        if day.isoformat() != text:
            raise ValueError(f"pooled.json: date must be YYYY-MM-DD: {text!r}")
        dates.append(day)
    pilot = [dt.date(dates[0].year, 2, 1)]
    full = [dt.date(dates[0].year, 2, day) for day in range(1, 8)]
    verdict = audit["verdict"]
    if dates == pilot:
        if verdict != "pilot_only":
            raise ValueError("February 1 pilot requires the pilot_only verdict")
    elif dates == full:
        if verdict not in ("service_improvement_supported", "service_improvement_not_supported"):
            raise ValueError("February 1–7 requires a final service improvement verdict")
    else:
        raise ValueError("pooled.json dates must be exactly February 1 or February 1–7 in order")
    digest = audit["cells_sha256"]
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise ValueError("pooled.json cells_sha256 must be a lowercase SHA-256 hex digest")
    return dates, verdict, digest


def read_cells(path, expected_digest):
    # Hash and parse the same bytes, so the audit applies to the plotted data.
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_digest:
        raise ValueError("cells.csv SHA-256 does not match pooled.json")
    cells = {}
    dates = set()
    try:
        with io.StringIO(data.decode("utf-8-sig"), newline="") as source:
            reader = csv.DictReader(source, strict=True)
            header = reader.fieldnames
            if (header is None or len(header) != len(COLUMNS)
                    or set(header) != set(COLUMNS)):
                raise ValueError("cells.csv must have exactly these columns: " + ", ".join(COLUMNS))
            for row in reader:
                line = reader.line_num
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"line {line}: wrong number of CSV fields")
                date_text = row["date"]
                try:
                    day = dt.date.fromisoformat(date_text)
                except ValueError:
                    raise ValueError(f"line {line}: invalid ISO date: {date_text!r}") from None
                if day.isoformat() != date_text:
                    raise ValueError(f"line {line}: date must be YYYY-MM-DD")
                minute = integer(row["minute"], "minute", line)
                zone = row["zone"]
                if minute not in MINUTES or zone not in ZONES:
                    raise ValueError(f"line {line}: out-of-grid minute or zone: {minute}, {zone!r}")
                key = (day, minute, zone)
                if key in cells:
                    raise ValueError(f"line {line}: duplicate cell {day}, {minute}, {zone}")
                values = {name: integer(row[name], name, line) for name in NUMERIC_COLUMNS}
                for name in NUMERIC_COLUMNS[:-1]:
                    if values[name] < 0:
                        raise ValueError(f"line {line}: {name} cannot be negative")
                off = max(0, values["off_pending"] - values["off_idle"])
                p3 = max(0, values["p3_pending"] - values["p3_idle"])
                if (values["off_deficit"] != off or values["p3_deficit"] != p3
                        or values["delta_deficit"] != p3 - off):
                    raise ValueError(f"line {line}: inconsistent shortage proxy or P3−OFF delta")
                cells[key] = (off, p3, p3 - off)
                dates.add(day)
    except csv.Error as exc:
        raise ValueError(f"malformed cells.csv: {exc}") from exc

    if not dates:
        raise ValueError("cells.csv contains no data rows")
    dates = sorted(dates)
    expected = len(MINUTES) * len(ZONES)
    for day in dates:
        missing = [(minute, zone) for minute in MINUTES for zone in ZONES
                   if (day, minute, zone) not in cells]
        if missing:
            minute, zone = missing[0]
            raise ValueError(
                f"{day}: incomplete paired grid: {len(missing)} of {expected} cells missing; "
                f"first missing minute={minute}, zone={zone}"
            )
    return dates, cells


def clock(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


def make_plot(dates, cells, verdict, output):
    # Divide before summing so large valid counts do not overflow while pooling.
    means = np.zeros((3, len(ZONES), len(MINUTES)), dtype=float)
    for day in dates:
        for y, zone in enumerate(ZONES):
            for x, minute in enumerate(MINUTES):
                means[:, y, x] += np.asarray(cells[(day, minute, zone)], dtype=float) / len(dates)

    shared_max = max(float(np.max(means[:2])), 1.0)
    delta_max = float(np.max(np.abs(means[2])))
    if delta_max == 0:
        delta_max = 1.0
    sequential = Normalize(vmin=0, vmax=shared_max)
    diverging = TwoSlopeNorm(vmin=-delta_max, vcenter=0, vmax=delta_max)

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 11,
        "axes.titlesize": 14, "axes.labelsize": 11,
        "figure.facecolor": "white", "axes.facecolor": "white",
    })
    fig, axes = plt.subplots(1, 3, figsize=(20, 7.5), layout="constrained")
    extent = (MINUTES[0] - 2.5, MINUTES[-1] + 2.5, len(ZONES) - 0.5, -0.5)
    images = []
    for ax, data, title, cmap, norm in zip(
        axes, means, ("OFF", "P3/30", "P3 − OFF"),
        ("viridis", "viridis", "RdBu_r"), (sequential, sequential, diverging),
    ):
        image = ax.imshow(data, cmap=cmap, norm=norm, interpolation="nearest",
                          aspect="auto", extent=extent, origin="upper")
        images.append(image)
        ax.set_title(title, fontweight="bold", pad=10)
        ticks = list(range(420, 1261, 120)) + [1350]
        ax.set_xticks(ticks, [clock(tick) for tick in ticks], rotation=45, ha="right")
        ax.set_yticks(range(len(ZONES)), ZONES)
        ax.set_xlabel("Simulation clock")
        ax.tick_params(axis="both", length=0, pad=5)
        for spine in ax.spines.values():
            spine.set_visible(False)
    axes[0].set_ylabel("Zone")
    sequential_bar = fig.colorbar(images[0], ax=axes[:2], location="bottom", pad=0.18,
                                  fraction=0.05, shrink=0.8)
    sequential_bar.set_label("Mean shortage proxy (shared scale)")
    delta_bar = fig.colorbar(images[2], ax=axes[2], location="bottom", pad=0.18,
                             fraction=0.05, shrink=0.8)
    delta_bar.set_label("Mean difference (P3 − OFF)")

    if len(dates) == 1:
        heading = f"One-day pilot | {dates[0].isoformat()} | n = 1 date"
    else:
        verdict_label = {
            "service_improvement_supported": "Service improvement supported",
            "service_improvement_not_supported": "Service improvement not supported",
        }[verdict]
        heading = (f"Matched shortage proxy | {dates[0].isoformat()} to "
                   f"{dates[-1].isoformat()} | n = {len(dates)} dates\n"
                   f"Summarizer verdict: {verdict_label}")
    fig.suptitle(heading, fontsize=18, fontweight="bold")
    fig.text(0.5, 0.015,
             "Observed shortage proxy = max(0, unpicked requests − idle taxis)\n"
             "Arithmetic mean across dates in cells.csv; lower is better. "
             "Positive delta indicates an increase.",
             ha="center", va="bottom", fontsize=11)
    # Reserve a band for the caption; constrained layout handles ticks and colorbars.
    fig.get_layout_engine().set(rect=(0, 0.085, 1, 0.915))
    try:
        # Exclusive creation prevents overwriting a prior results pass.
        with output.open("xb") as destination:
            fig.savefig(destination, format="png", dpi=150, facecolor="white")
    finally:
        plt.close(fig)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, required=True,
                        help="directory containing cells.csv and pooled.json; receives shortage-heatmap.png")
    args = parser.parse_args(argv)
    try:
        audit_dates, verdict, digest = read_audit(args.results_dir / "pooled.json")
        dates, cells = read_cells(args.results_dir / "cells.csv", digest)
        if dates != audit_dates:
            raise ValueError("cells.csv dates do not exactly match pooled.json dates")
        output = args.results_dir / "shortage-heatmap.png"
        make_plot(dates, cells, verdict, output)
    except (OSError, UnicodeError, ValueError, OverflowError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
