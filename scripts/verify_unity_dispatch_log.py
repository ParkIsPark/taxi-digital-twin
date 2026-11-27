#!/usr/bin/env python3
"""Check the public dispatch events in a Unity runtime CSV capture."""

import argparse
import csv
import math
import sys
from collections import deque


REQUIRED = {
    "event", "call_id", "request_minute", "event_minute",
    "origin", "destination", "passengers", "taxi",
}
PREVIOUS = {"assigned": "requested", "picked_up": "assigned", "dropped_off": "picked_up"}


class InvalidLog(Exception):
    def __init__(self, line, reason):
        super().__init__(f"line {line}: {reason}")


def verify(path, verify_all_completed, *, require_interpoint=True):
    calls = {}
    waiting = deque()
    active = {}  # taxi -> call id
    counts = {event: 0 for event in ("requested", "assigned", "picked_up", "dropped_off")}
    interpoint_completed = peak_active = peak_waiting = 0
    last_id = 0
    last_minute = -math.inf
    line = 1

    try:
        with open(path, encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            try:
                fields = reader.fieldnames
                if not fields or not REQUIRED.issubset(fields):
                    missing = REQUIRED - set(fields or [])
                    raise InvalidLog(1, "missing columns: " + ", ".join(sorted(missing)))
                if len(fields) != len(set(fields)):
                    raise InvalidLog(1, "duplicate column name")

                for row in reader:
                    line = reader.line_num
                    if None in row or any(value is None for value in row.values()):
                        raise InvalidLog(line, "wrong number of columns")
                    row = {key: value.strip() for key, value in row.items()}
                    event = row["event"]
                    if event not in counts:
                        raise InvalidLog(line, f"unknown event {event!r}")
                    try:
                        call_id = int(row["call_id"])
                    except ValueError:
                        raise InvalidLog(line, "invalid call_id") from None
                    if call_id <= 0:
                        raise InvalidLog(line, "call_id must be positive")
                    try:
                        request_minute = float(row["request_minute"])
                        event_minute = float(row["event_minute"])
                    except ValueError:
                        raise InvalidLog(line, "invalid minute") from None
                    if not math.isfinite(request_minute) or not math.isfinite(event_minute):
                        raise InvalidLog(line, "minutes must be finite")
                    if event_minute < last_minute:
                        raise InvalidLog(line, "event_minute decreased")
                    if event_minute < request_minute:
                        raise InvalidLog(line, "event_minute precedes request_minute")
                    last_minute = event_minute

                    origin, destination, passengers, taxi = (
                        row["origin"], row["destination"], row["passengers"], row["taxi"]
                    )
                    if not origin or not destination or not passengers:
                        raise InvalidLog(line, "origin, destination and passengers must be nonempty")
                    details = (request_minute, origin, destination, passengers)
                    if event == "requested":
                        if call_id in calls:
                            raise InvalidLog(line, f"call {call_id} requested more than once")
                        if call_id <= last_id:
                            raise InvalidLog(line, "request IDs are not increasing")
                        if taxi:
                            raise InvalidLog(line, "requested taxi must be blank")
                        last_id = call_id
                        calls[call_id] = {"stage": event, "details": details, "taxi": ""}
                        waiting.append(call_id)
                        peak_waiting = max(peak_waiting, len(waiting))
                    else:
                        call = calls.get(call_id)
                        if call is None or call["stage"] != PREVIOUS[event]:
                            raise InvalidLog(line, f"call {call_id} has out-of-order {event}")
                        if details != call["details"]:
                            raise InvalidLog(line, f"call {call_id} details changed")
                        if not taxi:
                            raise InvalidLog(line, f"call {call_id} has blank taxi")
                        if event == "assigned":
                            if not waiting or waiting[0] != call_id:
                                raise InvalidLog(line, f"call {call_id} assigned out of FIFO order")
                            if taxi in active:
                                raise InvalidLog(line, f"taxi {taxi!r} already active on call {active[taxi]}")
                            waiting.popleft()
                            call["taxi"] = taxi
                            active[taxi] = call_id
                            peak_active = max(peak_active, len(active))
                        elif taxi != call["taxi"]:
                            raise InvalidLog(line, f"call {call_id} taxi changed")
                        if event == "dropped_off":
                            del active[taxi]
                            if origin != destination:
                                interpoint_completed += 1
                        call["stage"] = event
                    counts[event] += 1
            except csv.Error as exc:
                raise InvalidLog(reader.line_num or 1, f"invalid CSV: {exc}") from None

    except (OSError, UnicodeError) as exc:
        raise InvalidLog(line, str(exc)) from None

    incomplete = counts["requested"] - counts["dropped_off"]
    if require_interpoint and not interpoint_completed:
        raise InvalidLog(line, "no completed inter-point trip")
    if verify_all_completed and incomplete:
        raise InvalidLog(line, f"{incomplete} requested trip(s) incomplete")
    return (
        f"requested={counts['requested']} assigned={counts['assigned']} "
        f"picked_up={counts['picked_up']} completed={counts['dropped_off']} "
        f"interpoint_completed={interpoint_completed} peak_active={peak_active} "
        f"peak_waiting={peak_waiting} incompletes={incomplete}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="runtime CSV log")
    parser.add_argument("--verify-all-completed", action="store_true")
    args = parser.parse_args()
    try:
        print(verify(args.path, args.verify_all_completed))
    except InvalidLog as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
