# diskrep-cli

`diskrep-cli` walks the immediate children of a directory, sums the files below each one, and prints the largest consumers. It is meant for quick capacity checks on servers where a full `du` run is too noisy or too slow.

## Quick start

Run it directly from a checkout:

```sh
python src/diskrep.py /var --top 15 --min-mb 100
```

Typical output:

```text
name        size  files  errors
lib       4.2 GiB  18231       0
log       1.8 GiB    914       2
cache   940.5 MiB   3011       0
```

The scan does not follow symlinks. Entries below `--min-mb` are omitted from the table.

## Options

| Flag | Default | Purpose |
| --- | --- | --- |
| `root` | required | File or directory to scan |
| `--top N` | `15` | Number of entries to print |
| `--min-mb N` | `0` | Minimum size in MiB; the threshold is inclusive |
| `--json` | off | Emit machine-readable JSON |
| `--save-db PATH` | off | Write scan rows to a SQLite database |

`--top` must be at least 1. Negative `--min-mb` values are rejected before scanning.

## JSON output

Use `--json` when another script needs the numbers:

```sh
python src/diskrep.py /srv --top 3 --min-mb 10 --json
```

The JSON form keeps raw `bytes` as well as the formatted `size` string. Entries are sorted the same way as the table output, and the threshold is applied first.

## How scanning works

Each immediate child of the root is measured separately. Regular files contribute their apparent size. Directories are walked recursively with `os.scandir`, and symlinks are skipped. Permission errors are counted per top-level entry instead of aborting the whole report.

Sizes use binary units: 1 MiB is 1,048,576 bytes. The threshold is applied after the scan, so an entry exactly at `--min-mb` is included. Ties are ordered by name.

## Saving a scan

`--save-db` stores the unfiltered scan in a SQLite table named `scans`. Rows for the same root are replaced on each run, which makes the file useful as a small audit trail rather than a cache.

## Development

```sh
python -m py_compile src/diskrep.py
python -m unittest discover -s tests -v
```

The project uses only the Python standard library.

## Limits

Reported sizes are apparent sizes, not allocated disk blocks. Sparse files can look larger than their physical footprint, and hard links are counted once per path encountered. The tool does not cross a mount boundary intentionally; it simply walks whatever is below the root.

## License

MIT. See `LICENSE`.
