#!/usr/bin/env python3
"""Plot the held-out Loop 16 forecast evaluation (no dispatch outcomes)."""
from __future__ import annotations

import argparse
import csv
import json
import math
from datetime import date
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
import numpy as np


ZONES = [f"{letter}{number}" for letter in "ABC" for number in range(1, 4)]
MODELS = ("E1", "calibrated")


def finite_number(value, description, *, nonnegative=False):
    if isinstance(value, bool):
        raise ValueError(f"{description} must be a finite number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{description} must be a finite number") from exc
    if not math.isfinite(number) or (nonnegative and number < 0):
        raise ValueError(f"{description} must be a finite{' nonnegative' if nonnegative else ''} number")
    return number


def same(a, b):
    # CSV and JSON are independently serialized floating point calculations.
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def read_evaluation(directory):
    with (directory / "summary.json").open(encoding="utf-8") as stream:
        summary = json.load(stream)
    if summary.get("protocol") != "loop16-v1":
        raise ValueError("summary.json is not a Loop 16 evaluation")
    candidate = summary["candidate"]["id"]
    if not isinstance(candidate, str) or not candidate:
        raise ValueError("summary.json has no frozen candidate ID")
    supported = summary["forecast_improvement_supported"]
    if not isinstance(supported, bool):
        raise ValueError("forecast_improvement_supported must be boolean")

    dates = summary["test_dates"]
    if not isinstance(dates, list) or not dates or any(not isinstance(d, str) for d in dates):
        raise ValueError("summary.json has invalid test_dates")
    if len(set(dates)) != len(dates):
        raise ValueError("duplicate test date")
    for day in dates:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError(f"invalid ISO test date: {day}")
    if dates != sorted(dates):
        raise ValueError("test dates must be chronological")

    daily = summary["daily"]
    if not isinstance(daily, list):
        raise ValueError("summary.json has invalid daily metrics")
    by_date = {}
    for row in daily:
        day = row["date"]
        if day in by_date or day not in dates:
            raise ValueError(f"unexpected or duplicate daily date: {day}")
        values = {model: finite_number(row[model]["mae_30min"],
                                      f"{day} {model} daily MAE", nonnegative=True)
                  for model in MODELS}
        difference = finite_number(row["paired_mae_30min_difference_calibrated_minus_E1"],
                                   f"{day} paired difference")
        if not same(difference, values["calibrated"] - values["E1"]):
            raise ValueError(f"{day}: daily paired difference is inconsistent")
        by_date[day] = values
    if set(by_date) != set(dates):
        raise ValueError("daily metrics do not cover exactly the test dates")

    pooled = {model: finite_number(summary[model]["mae_30min"],
                                   f"{model} pooled MAE", nonnegative=True)
              for model in MODELS}
    if supported != (candidate != "C0" and pooled["calibrated"] < pooled["E1"]):
        raise ValueError("forecast improvement flag is inconsistent with the summary")

    # Only the actual primary-metric rows are used: no averaging of horizon MAEs.
    metrics = {}
    with (directory / "metrics.csv").open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        required = {"date", "zone", "horizon", "model", "n", "mae"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError("metrics.csv is missing required columns")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("metrics.csv has duplicate columns")
        for row in reader:
            if row["horizon"] != "30min_total":
                continue
            day, zone, model = row["date"], row["zone"], row["model"]
            if day not in dates or zone not in ["ALL", *ZONES] or model not in MODELS:
                raise ValueError(f"unexpected primary metric row: {day}, {zone}, {model}")
            key = (day, zone, model)
            if key in metrics:
                raise ValueError(f"duplicate primary metric row: {key}")
            try:
                n = int(row["n"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid sample size for {key}") from exc
            if n <= 0:
                raise ValueError(f"invalid sample size for {key}")
            metrics[key] = (finite_number(row["mae"], f"MAE for {key}", nonnegative=True), n)

    for day in dates:
        for zone in ["ALL", *ZONES]:
            keys = [(day, zone, model) for model in MODELS]
            if any(key not in metrics for key in keys):
                raise ValueError(f"missing paired primary metrics for {day}, {zone}")
            if metrics[keys[0]][1] != metrics[keys[1]][1]:
                raise ValueError(f"unequal paired sample sizes for {day}, {zone}")
        for model in MODELS:
            if not same(metrics[(day, "ALL", model)][0], by_date[day][model]):
                raise ValueError(f"{day} {model}: summary and detailed MAE disagree")

    differences = np.array([
        [metrics[(day, zone, "calibrated")][0] - metrics[(day, zone, "E1")][0]
         for day in dates]
        for zone in ZONES
    ])
    return dates, by_date, differences, candidate, pooled, supported


def plot_evaluation(directory, output):
    dates, daily, differences, candidate, pooled, supported = read_evaluation(directory)
    if output.suffix.lower() != ".png":
        raise ValueError("output path must have a .png extension")

    x = np.arange(len(dates))
    labels = [date.fromisoformat(day).strftime("%Y-%m-%d") for day in dates]
    fig, (ax, heat_ax) = plt.subplots(
        2, 1, figsize=(11, 8), gridspec_kw={"height_ratios": [1, 1.35]},
        layout="constrained"
    )
    try:
        fig.suptitle("Loop 16 held-out forecast evaluation", fontsize=15, fontweight="bold")
        ax.plot(x, [daily[day]["E1"] for day in dates], color="#315b91", marker="o",
                linewidth=2.3, label="E1 baseline")
        ax.plot(x, [daily[day]["calibrated"] for day in dates], color="#b45a28",
                marker="x", markersize=8, linestyle="--", linewidth=1.8,
                label=f"Frozen candidate: {candidate}")
        ax.set_title("Daily paired primary error · all zones", loc="left", fontsize=11)
        ax.set_ylabel("30-minute total MAE\n(full-population calls)")
        ax.set_xticks(x, labels, rotation=30, ha="right")
        ax.grid(axis="y", alpha=0.25)
        ax.legend(loc="best", frameon=False)
        delta = pooled["calibrated"] - pooled["E1"]
        ax.text(0.01, 0.98,
                f"Pooled Δ = {delta:+.3f} calls · Forecast improvement supported: "
                f"{'yes' if supported else 'no'}",
                transform=ax.transAxes, ha="left", va="top", fontsize=9,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85})

        max_abs = float(np.max(np.abs(differences)))
        # A nonzero display range is needed by Matplotlib when every difference is zero.
        limit = max_abs if max_abs > 0 else 1.0
        norm = Normalize(vmin=-limit, vmax=limit)
        cmap = plt.get_cmap("RdBu_r")
        image = heat_ax.imshow(differences, cmap=cmap, norm=norm, aspect="auto")
        heat_ax.set_title("Zone × date: candidate MAE − E1 MAE", loc="left", fontsize=11)
        heat_ax.set_xticks(x, labels, rotation=30, ha="right")
        heat_ax.set_yticks(np.arange(len(ZONES)), ZONES)
        heat_ax.set_xlabel("Test date (NYC wall time)")
        heat_ax.set_ylabel("Zone")
        for i in range(len(ZONES)):
            for j in range(len(dates)):
                value = differences[i, j]
                rgba = cmap(norm(value))
                luminance = 0.2126 * rgba[0] + 0.7152 * rgba[1] + 0.0722 * rgba[2]
                text = "0" if value == 0 else f"{value:+.2g}"
                heat_ax.text(j, i, text, ha="center", va="center", fontsize=8,
                             color="black" if luminance > 0.55 else "white")
        colorbar = fig.colorbar(image, ax=heat_ax, pad=0.02, shrink=0.9,
                                ticks=[0] if max_abs == 0 else None)
        colorbar.set_label("Δ 30-minute total MAE (calls)\nnegative = lower error; positive = higher error")
        if max_abs == 0:
            heat_ax.text(0.99, 1.01, "All differences are zero", transform=heat_ax.transAxes,
                         ha="right", va="bottom", fontsize=9)

        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, format="png", dpi=160)
    finally:
        plt.close(fig)


def plot_operations(directory, output):
    """Plot the metrics and eligibility reported by summarize_loop16.py."""
    if output.suffix.lower() != ".png":
        raise ValueError("operations output path must have a .png extension")
    with (directory / "daily.json").open(encoding="utf-8") as stream:
        daily = json.load(stream)
    with (directory / "pooled.json").open(encoding="utf-8") as stream:
        pooled = json.load(stream)

    dates = ["2025-02-08", "2025-02-12"]
    rows = daily["dates"]
    if not isinstance(rows, list) or len(rows) != len(dates):
        raise ValueError("daily.json must contain the two Loop 16 dates")
    by_date = {}
    for row in rows:
        day = row["date"]
        if day not in dates or day in by_date:
            raise ValueError(f"unexpected or duplicate operations date: {day}")
        by_date[day] = row
    if set(by_date) != set(dates) or pooled["dates"] != dates:
        raise ValueError("daily and pooled operations dates do not match Loop 16")
    eligible = pooled["eligible"]
    if not isinstance(eligible, bool):
        raise ValueError("pooled eligibility must be boolean")

    groups = [by_date[day] for day in dates] + [pooled]
    panels = (
        ("all_calls_mean_wait_minutes", "All-calls mean wait", "Minutes per call"),
        ("final_unpicked", "Final unpicked", "Calls"),
        ("mean_shortage_proxy", "Mean shortage proxy",
         "Mean max(0, pending calls − idle vehicles)\nper zone-snapshot"),
        ("empty_distance_units", "Empty distance",
         "Simulation distance units (pickup + reposition)"),
    )
    values = {
        (key, arm): [finite_number(group[arm][key], f"{key} {arm}", nonnegative=True)
                     for group in groups]
        for key, _, _ in panels for arm in ("E1", "candidate")
    }
    x = np.arange(len(groups))
    labels = [*dates, "Pooled\n2025-02-08 + 2025-02-12"]
    display_formats = {
        "all_calls_mean_wait_minutes": ".2f",
        "final_unpicked": ",.0f",
        "mean_shortage_proxy": ".4f",
        "empty_distance_units": ",.0f",
    }
    fig, axes = plt.subplots(2, 2, figsize=(12, 9), layout="constrained")
    try:
        fig.suptitle(
            "Loop 16 · Unity forecast swap\n"
            + ("Operational improvement: supported" if eligible
               else "Operational improvement: not supported"),
            fontsize=15, fontweight="bold"
        )
        for ax, (key, title, unit) in zip(axes.flat, panels):
            for arm, offset, color, label in (
                    ("E1", -0.19, "#315b91", "E1 baseline"),
                    ("candidate", 0.19, "#b45a28", "Calibrated candidate")):
                heights = values[(key, arm)]
                bars = ax.bar(x + offset, heights, width=0.38, color=color, label=label)
                for bar, value in zip(bars, heights):
                    ax.annotate(f"{value:{display_formats[key]}}",
                                (bar.get_x() + bar.get_width() / 2, value),
                                xytext=(0, 3), textcoords="offset points",
                                ha="center", va="bottom", fontsize=8)
            ax.set_title(title, loc="left", fontsize=11)
            ax.set_ylabel(unit)
            ax.set_xticks(x, labels, fontsize=9)
            ax.set_ylim(bottom=0)
            if all(value == 0 for arm in ("E1", "candidate")
                   for value in values[(key, arm)]):
                ax.set_ylim(0, 1)
            else:
                ax.set_ylim(0, 1.25 * max(value for arm in ("E1", "candidate")
                                          for value in values[(key, arm)]))
            ax.grid(axis="y", alpha=0.25)
            ax.set_axisbelow(True)
        axes[0, 0].legend(loc="best", frameon=False, fontsize=9)
        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, format="png", dpi=160)
    finally:
        plt.close(fig)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evaluation_dir", type=Path, nargs="?", help="directory produced by calibrate_loop16.py evaluate")
    parser.add_argument("output_png", type=Path, nargs="?", help="output forecast PNG path")
    parser.add_argument("--operations-result", type=Path,
                        help="directory containing summarize_loop16 daily.json and pooled.json")
    parser.add_argument("--operations-output", type=Path, help="output operations PNG path")
    args = parser.parse_args(argv)
    if (args.evaluation_dir is None) != (args.output_png is None):
        parser.error("evaluation_dir and output_png must be supplied together")
    if (args.operations_result is None) != (args.operations_output is None):
        parser.error("--operations-result and --operations-output must be supplied together")
    if args.evaluation_dir is None and args.operations_result is None:
        parser.error("supply a forecast evaluation, an operations result, or both")
    if (args.output_png is not None and args.operations_output is not None and
            args.output_png.resolve() == args.operations_output.resolve()):
        parser.error("forecast and operations outputs must be different paths")
    try:
        if args.evaluation_dir is not None:
            plot_evaluation(args.evaluation_dir, args.output_png)
        if args.operations_result is not None:
            plot_operations(args.operations_result, args.operations_output)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
