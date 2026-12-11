#!/usr/bin/env python3
'''Summarize disk usage by top-level directory.'''

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sqlite3
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Sequence

MIB = 1024 * 1024


@dataclass(frozen=True)
class Entry:
    '''One top-level file or directory in a scan.'''
    name: str
    bytes: int
    files: int
    errors: int

    @property
    def mib(self) -> float:
        return self.bytes / MIB


def human_bytes(size: int) -> str:
    '''Return a compact binary-prefix size string.'''
    units = ('B', 'KiB', 'MiB', 'GiB', 'TiB')
    value = float(size)
    index = 0
    while value >= 1024.0 and index < len(units) - 1:
        value /= 1024.0
        index += 1
    if index == 0:
        return f'{int(value)} B'
    return f'{value:.1f} {units[index]}'


def _walk_size(path: Path) -> tuple[int, int, int]:
    total = 0
    files = 0
    errors = 0
    try:
        with os.scandir(path) as iterator:
            for item in iterator:
                try:
                    if item.is_dir(follow_symlinks=False):
                        child_bytes, child_files, child_errors = _walk_size(Path(item.path))
                        total += child_bytes
                        files += child_files
                        errors += child_errors
                    elif item.is_file(follow_symlinks=False):
                        total += item.stat(follow_symlinks=False).st_size
                        files += 1
                except OSError:
                    errors += 1
    except OSError:
        errors += 1
    return total, files, errors


def scan(root: Path) -> list[Entry]:
    '''Measure every top-level child of root without following symlinks.'''
    root = root.resolve()
    if root.is_file():
        try:
            stat = root.stat()
        except OSError:
            return [Entry(root.name, 0, 0, 1)]
        return [Entry(root.name, stat.st_size, 1, 0)]

    entries: list[Entry] = []
    try:
        children = sorted(root.iterdir(), key=lambda item: item.name.lower())
    except OSError:
        return [Entry(root.name, 0, 0, 1)]

    for child in children:
        try:
            if child.is_symlink():
                continue
            if child.is_dir():
                size, files, errors = _walk_size(child)
                entries.append(Entry(child.name, size, files, errors))
            elif child.is_file():
                entries.append(Entry(child.name, child.stat().st_size, 1, 0))
        except OSError:
            entries.append(Entry(child.name, 0, 0, 1))
    return entries


def select(entries: Iterable[Entry], top: int, min_bytes: int) -> list[Entry]:
    '''Filter by size and return the largest entries first.'''
    filtered = [entry for entry in entries if entry.bytes >= min_bytes]
    filtered.sort(key=lambda entry: (-entry.bytes, entry.name.lower()))
    return filtered[:top]


def format_table(entries: Sequence[Entry]) -> str:
    '''Render entries as a fixed-width text table.'''
    if not entries:
        return 'no entries matched'
    width = max(4, max(len(entry.name) for entry in entries))
    lines = [
        'name'.ljust(width) + '  ' + 'size'.rjust(10) + '  ' + 'files'.rjust(7) + '  errors'
    ]
    for entry in entries:
        lines.append(
            entry.name.ljust(width)
            + '  '
            + human_bytes(entry.bytes).rjust(10)
            + '  '
            + str(entry.files).rjust(7)
            + '  '
            + str(entry.errors).rjust(6)
        )
    return chr(10).join(lines)


def format_json(entries: Sequence[Entry], root: Path, min_bytes: int) -> str:
    '''Render entries as JSON with both raw and human-readable sizes.'''
    payload = {
        'root': str(root),
        'min_bytes': min_bytes,
        'entries': [
            {**asdict(entry), 'size': human_bytes(entry.bytes)}
            for entry in entries
        ],
    }
    return json.dumps(payload, indent=2, sort_keys=True)


SCHEMA = '''
CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY,
    root TEXT NOT NULL,
    min_bytes INTEGER NOT NULL,
    scanned_at TEXT NOT NULL,
    name TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    files INTEGER NOT NULL,
    errors INTEGER NOT NULL
);
'''


def save_scan(
    database: Path,
    root: Path,
    min_bytes: int,
    entries: Sequence[Entry],
    scanned_at: str | None = None,
) -> None:
    '''Replace the stored rows for root with the current scan.'''
    stamp = scanned_at or dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    try:
        connection.executescript(SCHEMA)
        with connection:
            connection.execute('DELETE FROM scans WHERE root = ?', (str(root),))
            rows = [
                (str(root), min_bytes, stamp, entry.name, entry.bytes, entry.files, entry.errors)
                for entry in entries
            ]
            connection.executemany(
                'INSERT INTO scans '
                '(root, min_bytes, scanned_at, name, bytes, files, errors) '
                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                rows,
            )
    finally:
        connection.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='diskrep',
        description='Summarize disk usage by top-level directory.',
    )
    parser.add_argument('root', type=Path, help='file or directory to scan')
    parser.add_argument('--top', type=int, default=15, help='entries to show (default: 15)')
    parser.add_argument(
        '--min-mb',
        type=float,
        default=0.0,
        help='minimum size in MiB to include (default: 0)',
    )
    parser.add_argument('--json', action='store_true', help='emit JSON instead of a table')
    parser.add_argument(
        '--save-db',
        type=Path,
        help='write scan rows to this SQLite database',
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.top < 1:
        parser.error('--top must be at least 1')
    if args.min_mb < 0:
        parser.error('--min-mb must be zero or greater')
    if not args.root.exists():
        print(f'diskrep: path does not exist: {args.root}', file=sys.stderr)
        return 2

    min_bytes = int(args.min_mb * MIB)
    entries = scan(args.root)
    selected = select(entries, args.top, min_bytes)
    if args.save_db is not None:
        save_scan(args.save_db, args.root.resolve(), min_bytes, entries)
    if args.json:
        print(format_json(selected, args.root.resolve(), min_bytes))
    else:
        print(format_table(selected))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
