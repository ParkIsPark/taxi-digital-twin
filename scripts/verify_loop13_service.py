#!/usr/bin/env python3
"""Verify the local policy service's Loop 13 editor and legacy contracts."""
from __future__ import annotations

import argparse
import csv
import hashlib
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PARAMETERS = [
    {"preset": 1, "step": 0.05, "cap": 1.25},
    {"preset": 2, "step": 0.10, "cap": 1.50},
    {"preset": 3, "step": 0.20, "cap": 1.80},
]
POINT_IDS = {f"{letter}{number}" for letter in "ABC" for number in range(1, 4)}
POINT_KEYS = {"point_id", "predicted_demand_30m", "idle_taxis", "gap", "multiplier"}
LEGACY_KEYS = {"decision_minute", "points", "session_id", "observations_sha256"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def default_observations():
    matches = sorted(path for path in ROOT.rglob("observed_features.csv") if path.is_file())
    require(len(matches) == 1,
            f"expected one repo observed_features.csv, found {len(matches)}; use --observations")
    return matches[0]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wait_for_port(process, path):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        code = process.poll()
        require(code is None, f"service exited during startup ({code})")
        try:
            port = int(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))
            continue
        require(1 <= port <= 65535, f"invalid service port: {port}")
        return port
    raise ValueError("service did not publish its port within 45 seconds")


def tick(port, minute, **options):
    payload = {"mode": "policy", "decision_minute": minute, "points": [
        {"point_id": point, "request_count": 2, "idle_taxis": 1, "inbound_taxis": 0}
        for point in sorted(POINT_IDS)
    ], **options}
    connection = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("POST", "/tick", json.dumps(payload).encode("utf-8"),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def check_service(port, output, observations_hash):
    selection = json.loads((output / "selection.json").read_text(encoding="utf-8"))
    require(isinstance(selection, dict), "selection manifest is not an object")
    require(selection.get("policy_parameters") == PARAMETERS,
            f"unexpected policy_parameters: {selection.get('policy_parameters')!r}")
    model = selection.get("selected_model")
    require(isinstance(model, str) and model.strip(), "selection has no selected_model")
    session = selection.get("session_id")
    require(isinstance(session, str) and re.fullmatch(r"[0-9a-f]{32}", session),
            "selection has no valid session_id")
    require(selection.get("observations_sha256") == observations_hash,
            "selection observations hash does not match the input file")

    for minute, preset in ((425, 3), (430, 0), (435, None)):
        options = {} if preset is None else {"policy_preset": preset, "confirm_preset": True}
        status, body = tick(port, minute, **options)
        require(status == 200, f"{minute}: expected HTTP 200, got {status}: {body!r}")
        keys = LEGACY_KEYS if preset is None else LEGACY_KEYS | {"policy_preset"}
        require(isinstance(body, dict) and body.keys() == keys,
                f"{minute}: unexpected response shape")
        require(type(body["decision_minute"]) is int and body["decision_minute"] == minute
                and body["session_id"] == session
                and body["observations_sha256"] == observations_hash,
                f"{minute}: response time or identity mismatch")
        if preset is not None:
            require(type(body["policy_preset"]) is int and body["policy_preset"] == preset,
                    f"{minute}: incorrect confirmed policy preset")
        points = body["points"]
        require(isinstance(points, list) and len(points) == 9
                and all(isinstance(point, dict) and point.keys() == POINT_KEYS
                        and isinstance(point["point_id"], str) for point in points)
                and {point["point_id"] for point in points} == POINT_IDS,
                f"{minute}: expected one legacy-shaped result per point A1 through C3")

    status, body = tick(port, 440, policy_preset=1, confirm_preset="true")
    require(status == 400, f"invalid confirm_preset: expected HTTP 400, got {status}: {body!r}")
    with (output / "policy" / "policies.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    require(rows == [["decision_minute", "policy_preset"], ["425", "3"],
                     ["430", "0"], ["435", "2"]], f"unexpected policy CSV rows: {rows!r}")


def verify(observations, output):
    observations_hash = sha256(observations)
    output.mkdir(parents=True, exist_ok=False)
    with (output / "service.stderr.log").open("wb") as stderr:
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "scripts" / "taxi_policy_service.py"),
             "--observations", str(observations), "--output-dir", str(output),
             "--editor-autoconnect", "--editor-owner-stdin"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr,
        )
        try:
            port = wait_for_port(process, output / "port.txt")
            check_service(port, output, observations_hash)
            require(process.poll() is None, "service exited before owner pipe was closed")
            process.stdin.close()
            try:
                code = process.wait(timeout=4)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("service did not exit within 4 seconds of owner pipe EOF") from exc
            require(code == 0, f"service exited with status {code} after owner pipe EOF")
        finally:
            # Cleanup is not evidence that the service honored the owner pipe.
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            process.stdin.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, help="defaults to the repo observed_features.csv")
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory (must not exist)")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    try:
        verify((args.observations or default_observations()).resolve(), output)
    except (ValueError, OSError, HTTPException, csv.Error) as exc:
        print(f"loop13-service: FAIL: {exc}", file=sys.stderr)
        return 1
    print("loop13-service: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
