"""Generate a small, explicitly synthetic TLC-shaped input."""
from pathlib import Path
import pandas as pd

rows = []
for index, hour in enumerate(pd.date_range('2025-01-01', periods=96, freq='h')):
    for zone in (1, 2, 3):
        for minute in range(1 + (index + zone) % 4):
            rows.append({'request_datetime': hour + pd.Timedelta(minutes=minute), 'PULocationID': zone})
pd.DataFrame(rows).to_csv(Path(__file__).with_name('synthetic_tlc.csv'), index=False)
print('Created synthetic_tlc.csv (synthetic data)')
