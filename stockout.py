"""Verify the source, then build deterministic stockout summaries and dashboard."""
import argparse
import csv
import hashlib
import json
import time
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import duckdb

ROOT = Path(__file__).resolve().parent
BLOCK = 1024 * 1024
COLUMNS = {
    'summary': ('period', 'dates', 'product_days', 'observed_hours', 'stockout_hours',
                'affected_days', 'full_window_days'),
    'daily': ('day', 'split', 'product_days', 'observed_hours', 'stockout_hours'),
    'by_hour': ('hour', 'observed_hours', 'stockout_hours'),
    'by_weekday_hour': ('weekday', 'hour', 'observed_hours', 'stockout_hours'),
    'by_category': ('management_group_id', 'first_category_id', 'product_days',
                    'observed_hours', 'stockout_hours'),
}
ORDERS = {'summary': "period <> 'all', period", 'daily': 'day, split', 'by_hour': 'hour',
          'by_weekday_hour': 'weekday, hour', 'by_category': 'management_group_id, first_category_id'}


def verify(path, item):
    if path.stat().st_size != item['bytes']:
        raise ValueError(f'{item["name"]}: byte size differs from source lock')
    with path.open('rb') as file:
        if hashlib.file_digest(file, 'sha256').hexdigest() != item['sha256']:
            raise ValueError(f'{item["name"]}: SHA-256 differs from source lock')


def acquire(cache, item, offline=False):
    dest = cache / item['name']
    if dest.exists():
        verify(dest, item)
        return dest
    if offline:
        raise FileNotFoundError(f'Pinned cache is missing {dest}; download it first.')
    cache.mkdir(parents=True, exist_ok=True)
    req = Request(item['url'], headers={'User-Agent': 'inventory-stockout-analysis/1.0', 'Accept': '*/*'})
    for attempt in range(3):
        temp = None
        try:
            with NamedTemporaryFile(dir=cache, prefix=dest.stem + '-', suffix='.part', delete=False) as file:
                temp = Path(file.name)
                with urlopen(req, timeout=45) as response:
                    size = 0
                    while chunk := response.read(BLOCK):
                        size += len(chunk)
                        if size > item['bytes']:
                            raise ValueError(f'{item["name"]}: download exceeds pinned byte size')
                        file.write(chunk)
            verify(temp, item)
            if dest.exists():
                verify(dest, item)
            else:
                temp.replace(dest)
            return dest
        except (URLError, TimeoutError, ConnectionError) as error:
            if attempt == 2 or (isinstance(error, HTTPError) and error.code not in (429, 500, 502, 503, 504)):
                raise RuntimeError(f'Download failed for {item["name"]}: {type(error).__name__}') from None
            time.sleep(2 ** attempt)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    raise AssertionError('unreachable')


def validate(con):
    invalid = con.execute('''SELECT count(*) FROM source WHERE
      split IS NULL OR city_id IS NULL OR store_id IS NULL OR product_id IS NULL
      OR management_group_id IS NULL OR first_category_id IS NULL
      OR NOT coalesce(regexp_full_match(dt, '[0-9]{4}-[0-9]{2}-[0-9]{2}'), false)
      OR try_cast(dt AS DATE) IS NULL OR len(hours_stock_status) IS DISTINCT FROM 24
      OR list_count(hours_stock_status) IS DISTINCT FROM 24
      OR list_min(hours_stock_status) < 0 OR list_max(hours_stock_status) > 1
      OR stock_hour6_22_cnt IS DISTINCT FROM list_sum(hours_stock_status[7:22])''').fetchone()[0]
    if invalid:
        raise ValueError(f'{invalid:,} invalid source row(s)')
    if con.execute('''SELECT 1 FROM source GROUP BY city_id, store_id, product_id, dt
                       HAVING count(*) > 1 LIMIT 1''').fetchone():
        raise ValueError('duplicate city/store/product/date key')


def validate_release(con, lock):
    pairs = lock['store_product_pairs']
    if con.execute('SELECT count(DISTINCT (city_id, store_id, product_id)) FROM days').fetchone()[0] != pairs:
        raise ValueError('Unexpected store-product roster')
    found = con.execute('''SELECT split, min(day), max(day), count(DISTINCT day), count(*),
                            count(DISTINCT (city_id, store_id, product_id))
                            FROM days GROUP BY 1 ORDER BY 1''').fetchall()
    expected = []
    for item in lock['files']:
        start, end = (date.fromisoformat(item[k]) for k in ('start', 'end'))
        n = (end - start).days + 1
        expected.append((item['split'], start, end, n, n * pairs, pairs))
    if found != sorted(expected):
        raise ValueError('Split dates, complete daily coverage, or roster differ from source lock')


def analyze(con, lock=None):
    validate(con)
    con.execute((ROOT / 'analysis.sql').read_text(encoding='utf-8'))
    if lock is not None:
        validate_release(con, lock)
    # Table and order fragments are constants defined above, not input strings.
    result = {name: con.execute(f'SELECT * FROM {name} ORDER BY {order}').fetchall()
              for name, order in ORDERS.items()}
    total = result['summary'][0]
    if total[2] == 0:
        raise ValueError('No source rows')
    for name in ('daily', 'by_hour', 'by_weekday_hour', 'by_category'):
        sums = tuple(sum(row[-i] for row in result[name]) for i in (2, 1))
        if sums != total[3:5]:
            raise ValueError(f'{name}: observed/stockout hours fail reconciliation')
    return result


def write_outputs(out, result, lock, scope):
    from dashboard import render

    out.mkdir(parents=True, exist_ok=True)
    for name, rows in result.items():
        with (out / f'{name}.csv').open('w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file, lineterminator='\n')
            writer.writerow(COLUMNS[name])
            writer.writerows(rows)
    (out / 'audit.json').write_text(json.dumps({
        'dataset': lock['dataset'], 'revision': lock['revision'],
        'files': lock['files'], 'scope': scope,
        'checks': ['pinned size and sha256', 'valid ISO dates and binary hourly vectors',
                   'unique city/store/product/date', 'publisher counters reconcile',
                   'complete split panels and shared roster', 'all aggregate hour totals reconcile'],
    }, sort_keys=True, indent=2) + '\n', encoding='utf-8', newline='\n')
    (out / 'dashboard.html').write_text(render(result, lock, scope), encoding='utf-8', newline='\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / '.cache')
    parser.add_argument('--out', type=Path, default=ROOT / 'outputs')
    parser.add_argument('--offline', action='store_true', help='Require already verified cached downloads.')
    args = parser.parse_args()
    lock = json.loads((ROOT / 'source.lock.json').read_text(encoding='utf-8'))
    paths = [acquire(args.cache, item, args.offline) for item in lock['files']]
    with duckdb.connect(config={'threads': 4}) as con:
        for path, item in zip(paths, lock['files'], strict=True):
            con.read_parquet(str(path)).project('city_id, store_id, product_id, management_group_id, '
                'first_category_id, dt, stock_hour6_22_cnt, hours_stock_status'
            ).create_view('input_' + item['split'])
        con.execute('''CREATE TEMP VIEW source AS
                       SELECT 'train' AS split, * FROM input_train UNION ALL
                       SELECT 'eval' AS split, * FROM input_eval''')
        result = analyze(con, lock)
        cities, stores, series, categories = con.execute('''SELECT count(DISTINCT city_id),
            count(DISTINCT (city_id, store_id)), count(DISTINCT (city_id, store_id, product_id)),
            count(DISTINCT (management_group_id, first_category_id)) FROM days''').fetchone()
    scope = dict(cities=cities, stores=stores, store_product_pairs=series, categories=categories)
    write_outputs(args.out, result, lock, scope)
    total = result['summary'][0]
    print(f'{total[2]:,} product-days | {total[4]:,}/{total[3]:,} flagged hours | {total[4] / total[3]:.2%}')
    print(f'Wrote {args.out.resolve()}')


if __name__ == '__main__':
    main()
