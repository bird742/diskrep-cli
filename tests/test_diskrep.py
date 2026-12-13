import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import diskrep


class HumanBytesTest(unittest.TestCase):
    def test_binary_units(self):
        self.assertEqual(diskrep.human_bytes(0), '0 B')
        self.assertEqual(diskrep.human_bytes(1536), '1.5 KiB')
        self.assertEqual(diskrep.human_bytes(2 * 1024 * 1024), '2.0 MiB')


class ScanTest(unittest.TestCase):
    def test_counts_nested_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'alpha').mkdir()
            (root / 'alpha' / 'one.bin').write_bytes(b'12345')
            (root / 'beta').mkdir()
            (root / 'beta' / 'two.bin').write_bytes(b'1234567890')
            (root / 'root.txt').write_bytes(b'abc')

            entries = {entry.name: entry for entry in diskrep.scan(root)}

            self.assertEqual(entries['alpha'].bytes, 5)
            self.assertEqual(entries['alpha'].files, 1)
            self.assertEqual(entries['beta'].bytes, 10)
            self.assertEqual(entries['root.txt'].bytes, 3)

    def test_symlinks_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / 'target'
            target.mkdir()
            (target / 'file.bin').write_bytes(b'1234')
            link = root / 'link'
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError:
                self.skipTest('symlinks are not available')
            names = [entry.name for entry in diskrep.scan(root)]
            self.assertNotIn('link', names)


class SelectTest(unittest.TestCase):
    def test_filters_and_orders(self):
        entries = [
            diskrep.Entry('small', 10, 1, 0),
            diskrep.Entry('large', 100, 2, 0),
            diskrep.Entry('medium', 50, 3, 0),
        ]
        selected = diskrep.select(entries, top=2, min_bytes=20)
        self.assertEqual([entry.name for entry in selected], ['large', 'medium'])

    def test_threshold_is_inclusive(self):
        entries = [diskrep.Entry('edge', 20, 1, 0)]
        self.assertEqual(len(diskrep.select(entries, top=5, min_bytes=20)), 1)


class FormattingTest(unittest.TestCase):
    def test_table_has_header_and_row(self):
        text = diskrep.format_table([diskrep.Entry('alpha', 1024, 2, 0)])
        self.assertIn('name', text)
        self.assertIn('alpha', text)
        self.assertIn('1.0 KiB', text)

    def test_json_contains_human_size(self):
        payload = json.loads(
            diskrep.format_json([diskrep.Entry('alpha', 1024, 2, 0)], Path('/tmp'), 0)
        )
        self.assertEqual(payload['entries'][0]['size'], '1.0 KiB')
        self.assertEqual(payload['entries'][0]['bytes'], 1024)


class SaveScanTest(unittest.TestCase):
    def test_replaces_rows_for_same_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'scans.sqlite3'
            root = Path(tmp) / 'root'
            root.mkdir()
            first = [diskrep.Entry('old', 10, 1, 0)]
            second = [diskrep.Entry('new', 20, 2, 0), diskrep.Entry('other', 30, 3, 0)]

            diskrep.save_scan(database, root, 0, first, scanned_at='2024-01-01T00:00:00+00:00')
            diskrep.save_scan(database, root, 0, second, scanned_at='2024-01-02T00:00:00+00:00')

            connection = sqlite3.connect(database)
            try:
                rows = connection.execute(
                    'SELECT name, bytes FROM scans WHERE root = ? ORDER BY name',
                    (str(root),),
                ).fetchall()
            finally:
                connection.close()

            self.assertEqual(rows, [('new', 20), ('other', 30)])


if __name__ == '__main__':
    unittest.main()
