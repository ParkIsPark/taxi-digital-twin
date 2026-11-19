"""Fit the 3×3 Unity simulation to public TLC trips and build 5-minute features."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq


PERIODS_PER_DAY = 288
KERNEL_WIDTH_MIN = 18
HOLIDAYS = {"2025-01-01", "2025-01-20"}


def read_trips(path, timestamp, start, end, zones, party=False):
    columns = [timestamp, "PULocationID", "DOLocationID"]
    if party:
        columns.append("passenger_count")
    for batch in pq.ParquetFile(path).iter_batches(columns=columns):
        trips = batch.to_pandas()
        t = trips[timestamp]
        keep = t.ge(start) & t.lt(end) & trips.PULocationID.isin(zones)
        if party:
            keep &= trips.DOLocationID.isin(zones) & trips.passenger_count.isin(range(1, 7))
        trips = trips.loc[keep].rename(columns={timestamp: "time"})
        if not trips.empty:
            yield trips


def aggregate(fhv, yellow, points, start, end):
    days = pd.date_range(start, end, inclusive="left", freq="D")
    zones = dict(zip(points.tlc_zone_id, range(len(points))))
    day_type = (days.dayofweek >= 5).astype(int)
    observed = np.zeros((len(points), len(days), PERIODS_PER_DAY), dtype=np.int64)
    network = np.zeros_like(observed)
    destinations = np.zeros((len(points), 2, len(points)), dtype=np.int64)
    parties = np.zeros((len(points), 2, 6), dtype=np.int64)

    for trips in read_trips(fhv, "request_datetime", start, end, zones):
        origin = trips.PULocationID.map(zones).to_numpy()
        day = (trips.time.dt.normalize() - start).dt.days.to_numpy()
        slot = (trips.time.dt.hour * 12 + trips.time.dt.minute // 5).to_numpy()
        np.add.at(observed, (origin, day, slot), 1)
        internal = trips.DOLocationID.isin(zones).to_numpy()
        np.add.at(network, (origin[internal], day[internal], slot[internal]), 1)
        target = trips.loc[internal, "DOLocationID"].map(zones).to_numpy()
        np.add.at(destinations, (origin[internal], day_type[day[internal]], target), 1)

    for trips in read_trips(yellow, "tpep_pickup_datetime", start, end, zones, party=True):
        origin = trips.PULocationID.map(zones).to_numpy()
        weekend = trips.time.dt.dayofweek.ge(5).astype(int).to_numpy()
        party = trips.passenger_count.astype(int).to_numpy() - 1
        np.add.at(parties, (origin, weekend, party), 1)

    return days, day_type, observed, network, destinations, parties


def probabilities(frame, point, day, kind, values, counts, spread=0):
    total = counts.sum()
    if not total:
        raise ValueError(f"No observations for {point}, {day}, {kind}")
    for value, count in zip(values, counts):
        if count:
            frame.append((point, day, kind, value, spread, count / total, count))


def fit(points, day_type, network, destinations, parties):
    parameters = []
    statistics = []
    for i, point in enumerate(points):
        for day, name in enumerate(("weekday", "weekend")):
            counts = network[i, day_type == day]
            volumes, frequency = np.unique(counts.sum(axis=1), return_counts=True)
            probabilities(parameters, point, name, "daily_volume", volumes, frequency)
            half_hours = counts.reshape(-1, 48, 6).sum(axis=(0, 2))
            probabilities(parameters, point, name, "time", np.arange(15, 1440, 30), half_hours, KERNEL_WIDTH_MIN)
            probabilities(parameters, point, name, "destination", points, destinations[i, day])
            probabilities(parameters, point, name, "party", range(1, 7), parties[i, day])

            daily = pd.Series(counts.sum(axis=1))
            slots = pd.Series(counts.ravel())
            statistics.append((point, name, len(daily), int(daily.sum()), daily.mean(), daily.std(),
                               daily.skew(), daily.kurt(), slots.skew(), slots.kurt()))

    parameter_columns = ("point_id day_type kind value spread probability observed_frequency").split()
    statistics_columns = (
        "point_id day_type days network_requests mean_daily_requests std_daily_requests "
        "daily_skewness daily_excess_kurtosis five_min_skewness five_min_excess_kurtosis"
    ).split()
    return pd.DataFrame(parameters, columns=parameter_columns), pd.DataFrame(statistics, columns=statistics_columns)


def features(points, days, observed, network, weather_path):
    clock = pd.date_range(days[0], periods=len(days) * PERIODS_PER_DAY, freq="5min")
    dates = clock.normalize()
    weather = pd.read_csv(weather_path, parse_dates=["DATE"]).set_index("DATE")
    weather = weather[["PRCP", "TMIN", "TMAX", "SNOW"]].rename(columns={
        "PRCP": "previous_day_rain_mm", "TMIN": "previous_day_low_c",
        "TMAX": "previous_day_high_c", "SNOW": "previous_day_snow_mm",
    })
    weather = weather.reindex(dates - pd.Timedelta(days=1)).reset_index(drop=True)
    tables = []
    for i, point in enumerate(points):
        count = pd.Series(observed[i].ravel())
        table = pd.DataFrame({
            "point_id": point,
            "timestamp_nyc": clock,
            "minute_of_day": clock.hour * 60 + clock.minute,
            "day_of_week": clock.dayofweek,
            "is_us_federal_holiday": dates.strftime("%Y-%m-%d").isin(HOLIDAYS),
            "request_count": count,
            "network_request_count": network[i].ravel(),
            "lag_5min": count.shift(1),
            "lag_30min": count.shift(6),
            "lag_1hour": count.shift(12),
            "mean_previous_hour": count.shift(1).rolling(12).mean(),
        })
        tables.append(pd.concat([table, weather], axis=1))
    return pd.concat(tables, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fhv", type=Path, required=True)
    parser.add_argument("--yellow", type=Path, required=True)
    parser.add_argument("--weather", type=Path, required=True)
    parser.add_argument("--points", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    args = parser.parse_args()

    points = pd.read_csv(args.points)
    if len(points) != 9 or not points.point_id.is_unique or not points.tlc_zone_id.is_unique:
        raise ValueError("Expected nine distinct city points and TLC zones")
    days, types, observed, network, destinations, parties = aggregate(
        args.fhv, args.yellow, points, pd.Timestamp("2025-01-01"), pd.Timestamp("2025-02-01"),
    )
    parameters, statistics = fit(points.point_id.tolist(), types, network, destinations, parties)
    folder = args.points.parent
    parameters.to_csv(folder / "point_distributions.csv", index=False, float_format="%.10f")
    statistics.to_csv(folder / "point_statistics.csv", index=False, float_format="%.6f")
    args.features.parent.mkdir(parents=True, exist_ok=True)
    features(points.point_id.tolist(), days, observed, network, args.weather).to_csv(
        args.features, index=False, float_format="%.4f",
    )
    print(f"{observed.sum():,} requests, {network.sum():,} within the nine zones, {parties.sum():,} party observations")


if __name__ == "__main__":
    main()
