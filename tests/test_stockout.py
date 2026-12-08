import hashlib
import tempfile
import unittest
from pathlib import Path

import duckdb

import stockout


def fixture(con):
    con.execute('''CREATE TABLE source (split VARCHAR, city_id BIGINT, store_id BIGINT,
      product_id BIGINT, management_group_id BIGINT, first_category_id BIGINT,
      dt VARCHAR, stock_hour6_22_cnt INTEGER, hours_stock_status BIGINT[])''')
    for product, day, hours, count in [(1, '2024-04-01', [5, 6, 21, 22], 2),
                                       (2, '2024-04-01', list(range(6, 22)), 16),
                                       (1, '2024-04-02', [22], 0)]:
        con.execute('INSERT INTO source VALUES (?,0,0,?,7,3,?,?,?)',
                    ['example', product, day, count, [int(i in hours) for i in range(24)]])


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect()
        self.addCleanup(self.con.close)
        fixture(self.con)

    def test_half_open_window_and_weighted_counts(self):
        result = stockout.analyze(self.con)
        self.assertEqual(result['summary'][0][2:], (3, 48, 18, 2, 1))
        self.assertEqual(result['by_hour'][0], (6, 3, 2))
        self.assertEqual(result['by_hour'][-1], (21, 3, 2))
        self.assertEqual(result['by_weekday_hour'][0], (1, 6, 2, 2))
        self.assertEqual(result['by_category'][0], (7, 3, 3, 48, 18))
        self.assertEqual(result['daily'][-1][2:], (1, 16, 0))

    def test_duplicate_store_product_day_fails(self):
        self.con.execute('INSERT INTO source SELECT * FROM source LIMIT 1')
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            stockout.analyze(self.con)

    def test_null_hour_flags_fail(self):
        self.con.execute('UPDATE source SET hours_stock_status = [NULL] || hours_stock_status[2:]')
        with self.assertRaisesRegex(ValueError, 'invalid'):
            stockout.analyze(self.con)

    def test_publisher_day_counter_mismatch_fails(self):
        self.con.execute('UPDATE source SET stock_hour6_22_cnt = 0')
        with self.assertRaisesRegex(ValueError, 'invalid'):
            stockout.analyze(self.con)

    def test_invalid_date_fails(self):
        self.con.execute("UPDATE source SET dt = '2024-02-30'")
        with self.assertRaisesRegex(ValueError, 'invalid'):
            stockout.analyze(self.con)


class CacheTests(unittest.TestCase):
    def test_hash_mismatch_preserves_existing_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'train.parquet'
            p.write_bytes(b'bad')
            lock = {'name': p.name, 'bytes': 3, 'sha256': hashlib.sha256(b'abc').hexdigest()}
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                stockout.acquire(Path(tmp), lock)
            self.assertEqual(p.read_bytes(), b'bad')

    def test_verified_download_from_local_http(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'abc')

            def log_message(self, format, *args):
                pass

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server, tempfile.TemporaryDirectory() as tmp:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                lock = {'name': 'eval.parquet', 'bytes': 3, 'sha256': hashlib.sha256(b'abc').hexdigest(),
                        'url': f'http://127.0.0.1:{server.server_port}/fixture'}
                cache = Path(tmp) / 'new-cache'
                self.assertEqual(stockout.acquire(cache, lock).read_bytes(), b'abc')
                self.assertEqual(list(cache.iterdir()), [cache / 'eval.parquet'])
                with self.assertRaisesRegex(ValueError, 'byte size'):
                    stockout.acquire(cache, lock | {'name': 'train.parquet', 'bytes': 2})
                self.assertEqual(list(cache.iterdir()), [cache / 'eval.parquet'])
            finally:
                server.shutdown()
                thread.join()
