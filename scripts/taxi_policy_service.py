#!/usr/bin/env python3
"""Local, in-memory demand prediction and dispatch policy service."""
from __future__ import annotations

import os
os.environ.setdefault("OMP_NUM_THREADS", "2")

import argparse
import csv
from decimal import Decimal
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from math import isfinite
from pathlib import Path
import sys
import threading
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from module2_preprocessing import live_demand
from module3_prediction.frozen_forecast import FrozenForecast
from module4_dispatch import dispatch

TICK_COLUMNS = ("decision_minute", "point_id", "request_count", "idle_taxis", "inbound_taxis",
                "predicted_demand_30m", "gap", "multiplier")
PREDICTION_COLUMNS = ("point_id", "forecast_at", "target_time", "horizon_minutes", "predicted_calls")
POLICY_COLUMNS = ("decision_minute", "policy_preset")
POLICY_PARAMETERS = {
    1: (Decimal("0.05"), Decimal("1.25")),
    2: (Decimal("0.10"), Decimal("1.50")),
    3: (Decimal("0.20"), Decimal("1.80")),
}


def validate_tick(payload):
    if not isinstance(payload, dict):
        raise ValueError("body must be an object")
    mode = payload.get("mode")
    if mode not in ("baseline", "policy"):
        raise ValueError("mode must be baseline or policy")
    preset = payload.get("policy_preset", 0 if mode == "baseline" else 2)
    if type(preset) not in (int, float) or preset not in (0, 1, 2, 3):
        raise ValueError("policy_preset must be 0, 1, 2, or 3")
    if mode == "baseline" and preset != 0:
        raise ValueError("baseline mode requires policy_preset 0")
    minute = payload.get("decision_minute")
    if type(minute) is not int or not 425 <= minute <= 1320 or minute % 5:
        raise ValueError("decision_minute must be a 5-minute boundary from 425 through 1320")
    if type(payload.get("forecast_buckets", False)) is not bool:
        raise ValueError("forecast_buckets must be a boolean")
    if type(payload.get("confirm_preset", False)) is not bool:
        raise ValueError("confirm_preset must be a boolean")
    points = payload.get("points")
    if not isinstance(points, list) or len(points) != len(dispatch.POINTS):
        raise ValueError("points must contain exactly nine points")
    seen = set()
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("each point must be an object")
        name = point.get("point_id")
        if not isinstance(name, str) or name not in dispatch.POINTS or name in seen:
            raise ValueError("points must contain each point A1 through C3 exactly once")
        seen.add(name)
        for field in ("request_count", "idle_taxis", "inbound_taxis"):
            value = point.get(field)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field} must be a nonnegative integer")
    if seen != dispatch.POINTS:
        raise ValueError("points must contain each point A1 through C3 exactly once")
    return mode, minute, sorted(points, key=lambda point: point["point_id"])


def append_rows(path, columns, rows):
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerows(rows)


def atomic_write_text(path, text):
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class PolicyService:
    def __init__(self, model, output, observations_sha256, forecasts_sha256=None, *,
                 editor_autoconnect=False):
        self.model = model
        self.output = output
        self.session_id = uuid4().hex
        self.observations_sha256 = observations_sha256
        output.mkdir(parents=True, exist_ok=True)
        selection = {**model.selection, "session_id": self.session_id,
                     "observations_sha256": self.observations_sha256}
        if forecasts_sha256 is not None:
            selection["forecasts_sha256"] = forecasts_sha256
        if editor_autoconnect:
            selection["policy_parameters"] = [
                {"preset": preset, "step": float(step), "cap": float(cap)}
                for preset in (1, 2, 3)
                for step, cap in (POLICY_PARAMETERS[preset],)
            ]
        selection_path = output / "selection.json"
        selection_text = json.dumps(selection, indent=2) + "\n"
        if editor_autoconnect:
            atomic_write_text(selection_path, selection_text)
        else:
            selection_path.write_text(selection_text, encoding="utf-8")
        for mode in ("baseline", "policy"):
            directory = output / mode
            directory.mkdir(parents=True, exist_ok=True)
            for filename, columns in (("ticks.csv", TICK_COLUMNS),
                                      ("predictions.csv", PREDICTION_COLUMNS),
                                      ("policies.csv", POLICY_COLUMNS)):
                with (directory / filename).open("w", encoding="utf-8", newline="") as handle:
                    csv.writer(handle, lineterminator="\n").writerow(columns)

    def tick(self, payload):
        mode, minute, points = validate_tick(payload)
        forecast_buckets = payload.get("forecast_buckets", False)
        preset = int(payload.get("policy_preset", 0 if mode == "baseline" else 2))
        frame = self.model.predict(minute, points)
        issue = (self.model.day + live_demand.pd.Timedelta(minutes=minute)).to_pydatetime()
        supply = {(point["point_id"], issue): point["idle_taxis"] for point in points}
        predictions = {key: {} for key in supply}
        prediction_rows = []
        for row in frame.itertuples(index=False):
            value = Decimal(str(float(row.predicted_calls)))
            predictions[(row.point_id, issue)][int(row.horizon_minutes)] = value
            prediction_rows.append((row.point_id, issue.isoformat(timespec="seconds"),
                                    row.target_time.isoformat(timespec="seconds"),
                                    int(row.horizon_minutes), str(value)))
        # OFF keeps the legacy calculation for shadow logging; the client ignores it.
        step, cap = POLICY_PARAMETERS[preset if preset else 2]
        results = dispatch.calculate(supply, predictions, step, cap)
        by_point = {point["point_id"]: point for point in points}
        response_points = []
        tick_rows = []
        for point, _decision, demand, idle, gap, multiplier in results:
            source = by_point[point]
            tick_rows.append((minute, point, source["request_count"], source["idle_taxis"],
                              source["inbound_taxis"], demand, gap, multiplier))
            response_points.append({"point_id": point, "predicted_demand_30m": float(demand),
                                    "idle_taxis": int(idle), "gap": float(gap),
                                    "multiplier": float(multiplier)})
            if forecast_buckets:
                point_predictions = predictions[(point, issue)]
                horizons = range(5, 31, 5)
                if any(h not in point_predictions for h in horizons):
                    raise ValueError("missing 5-minute forecast bucket")
                buckets = [float(point_predictions[h]) for h in horizons]
                if any(not isfinite(value) or value < 0 for value in buckets):
                    raise ValueError("forecast buckets must be finite and nonnegative")
                response_points[-1]["predicted_calls_5m"] = buckets
        directory = self.output / mode
        append_rows(directory / "predictions.csv", PREDICTION_COLUMNS, prediction_rows)
        append_rows(directory / "ticks.csv", TICK_COLUMNS, tick_rows)
        append_rows(directory / "policies.csv", POLICY_COLUMNS, [(minute, preset)])
        response = {"decision_minute": minute, "points": response_points, "session_id": self.session_id,
                    "observations_sha256": self.observations_sha256}
        if payload.get("confirm_preset", False):
            response["policy_preset"] = preset
        return response


def reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data, allow_nan=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/tick":
            self.reply(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
            if not 0 < length <= 1024 * 1024:
                raise ValueError("invalid content length")
            payload = json.loads(self.rfile.read(length).decode("utf-8"),
                                 parse_constant=reject_constant, object_pairs_hook=unique_object)
            response = self.server.policy.tick(payload)
        except (ValueError, UnicodeError, OverflowError) as exc:
            self.reply(400, {"error": str(exc), "session_id": self.server.policy.session_id,
                             "observations_sha256": self.server.policy.observations_sha256})
            return
        self.reply(200, response)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def watch_editor_owner():
    # The Editor holds the pipe's write end. The OS closes it even if the
    # Editor crashes, so the real Python process sees EOF through a venv launcher.
    try:
        while os.read(0, 4096):
            pass  # This pipe carries no commands; only its lifetime matters.
    except OSError:
        pass  # An unusable owner pipe also means we cannot stay owned.
    # Owner loss must not wait for model work or a blocked HTTP request to finish.
    # Exit the process directly rather than unwinding only this daemon thread.
    os._exit(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--forecasts", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--sim-date", "--date", default="2025-01-27")
    parser.add_argument("--sample-fraction", type=float, default=0.002)
    parser.add_argument("--seed", type=int, default=1907)
    parser.add_argument("--validation-start", default=None)
    parser.add_argument("--editor-autoconnect", action="store_true")
    parser.add_argument("--editor-owner-stdin", action="store_true",
                        help="exit when the owning Editor closes the stdin pipe")
    args = parser.parse_args()
    if args.editor_owner_stdin:
        if not args.editor_autoconnect:
            parser.error("--editor-owner-stdin requires --editor-autoconnect")
        threading.Thread(target=watch_editor_owner, name="editor-owner-stdin", daemon=True).start()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    port_file = args.output_dir / "port.txt"
    port_file.unlink(missing_ok=True)
    observations_sha256 = sha256_file(args.observations)
    forecasts_sha256 = None
    if args.forecasts is not None:
        forecasts_sha256 = sha256_file(args.forecasts)
        model = FrozenForecast(args.forecasts, args.sim_date, args.seed, args.sample_fraction)
    else:
        model = live_demand.LiveDemand(args.observations, args.sim_date, args.sample_fraction,
                                       args.seed, args.validation_start)
    policy = PolicyService(model, args.output_dir, observations_sha256, forecasts_sha256,
                           editor_autoconnect=args.editor_autoconnect)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.policy = policy
    try:
        port_text = f"{server.server_port}\n"
        if args.editor_autoconnect:
            atomic_write_text(port_file, port_text)
        else:
            port_file.write_text(port_text, encoding="utf-8")
        server.serve_forever()
    finally:
        server.server_close()
        port_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
