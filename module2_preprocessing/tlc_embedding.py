"""Convert TLC trip records into past-only demand-pattern embeddings."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def build_dataset(source, output, split, lookback=24, dimensions=4):
    source, output = Path(source), Path(output)
    if lookback < 2 or dimensions < 1 or dimensions > lookback:
        raise ValueError('Require lookback >= 2 and 1 <= dimensions <= lookback')
    if source.suffix.lower() == '.parquet':
        data = pd.read_parquet(source, columns=['request_datetime', 'PULocationID'])
    elif source.suffix.lower() == '.csv':
        data = pd.read_csv(source)
    else:
        raise ValueError('Input must be CSV or Parquet')
    missing = {'request_datetime', 'PULocationID'} - set(data.columns)
    if missing:
        raise ValueError('Missing columns: ' + ', '.join(sorted(missing)))
    data['timestamp'] = pd.to_datetime(data['request_datetime'], errors='coerce')
    data['zone'] = pd.to_numeric(data['PULocationID'], errors='coerce')
    valid = data['timestamp'].notna() & data['zone'].notna() & data['zone'].between(1, 263) & (data['zone'] % 1 == 0)
    dropped = int((~valid).sum())
    data = data.loc[valid].copy()
    if data.empty:
        raise ValueError('No valid records remain after filtering')
    data['region'] = data['zone'].astype(int).astype(str)
    data['timestamp'] = data['timestamp'].dt.floor('h')
    split = pd.Timestamp(split)
    if split.minute or split.second or split.microsecond or split.tzinfo is not None:
        raise ValueError('Split must be a naive timestamp on an hour boundary')
    counts = data.groupby(['region', 'timestamp']).size().rename('target_calls')
    start, end = data['timestamp'].min(), data['timestamp'].max()
    train_regions = sorted(data.loc[data.timestamp < split, 'region'].unique())
    if not train_regions:
        raise ValueError('No regions in training period')
    unknown = int((~data.region.isin(train_regions)).sum())
    grid = pd.MultiIndex.from_product([train_regions, pd.date_range(start, end, freq='h')], names=['region', 'timestamp'])
    frame = counts.reindex(grid, fill_value=0).reset_index()
    for lag in range(1, lookback + 1):
        frame[f'lag_{lag}h'] = frame.groupby('region')['target_calls'].shift(lag)
    frame = frame.dropna().copy()
    train = frame.loc[frame.timestamp < split].copy()
    validation = frame.loc[frame.timestamp >= split].copy()
    if train.empty or validation.empty or len(train) < dimensions:
        raise ValueError('Not enough training or validation hours for the selected split and lookback')
    lag_cols = [f'lag_{i}h' for i in range(1, lookback + 1)]
    model = make_pipeline(StandardScaler(), PCA(n_components=dimensions, random_state=0))
    model.fit(train[lag_cols])
    columns = [f'embedding_{i}' for i in range(1, dimensions + 1)]
    results = []
    for part in (train, validation):
        embedded = model.transform(part[lag_cols])
        result = part[['timestamp', 'region', 'lag_1h', 'target_calls']].copy()
        result['hour'] = part.timestamp.dt.hour
        result['day_of_week'] = part.timestamp.dt.dayofweek
        for idx, column in enumerate(columns):
            result[column] = embedded[:, idx]
        results.append(result)
    output.mkdir(parents=True, exist_ok=True)
    for name, result in zip(('train.csv', 'validation.csv'), results):
        result.to_csv(output / name, index=False)
    joblib.dump({'pipeline': model, 'lag_columns': lag_cols, 'regions': train_regions}, output / 'embedding_model.joblib')
    meta = {'input': str(source), 'split': str(split), 'observation_start': str(start), 'observation_end': str(end), 'lookback_hours': lookback, 'dimensions': dimensions, 'invalid_rows_excluded': dropped, 'validation_only_region_rows_excluded': unknown, 'train_rows': len(results[0]), 'validation_rows': len(results[1]), 'assumption': 'Complete observations over the entire inferred time range and same region coverage; zero-fill is not valid for outages.'}
    (output / 'metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    return results[0], results[1], meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--split', required=True)
    parser.add_argument('--lookback', type=int, default=24)
    parser.add_argument('--dimensions', type=int, default=4)
    args = parser.parse_args()
    try:
        _, _, meta = build_dataset(args.input, args.output, args.split, args.lookback, args.dimensions)
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
