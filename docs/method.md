# Measurement notes

This note records the measurement choices behind `diskrep-cli`. The CLI is intentionally smaller than `du`: it reports one row per immediate child of the requested root.

## Scope

- The root may be a directory or a regular file.
- For a directory, every immediate child becomes one candidate row.
- A child directory is walked recursively; a child file contributes its own size.
- Symbolic links are skipped at every level.
- Unreadable files or directories add to the `errors` counter for that row.

## Accumulation

Regular files contribute `st_size` from `os.scandir`. Directory totals are the sum of their regular-file descendants. Files are counted once per path; the scanner does not attempt inode-level deduplication.

The scanner uses apparent size rather than allocated blocks. This matches the expectation of a quick capacity report, but sparse files and compression can make apparent size differ from physical use.

## Threshold and ordering

`--min-mb` is converted to bytes with a binary MiB (1,048,576 bytes). Filtering happens after scanning. The comparison is inclusive, so an entry whose size equals the threshold remains in the output.

Rows are sorted by descending byte count. Name order breaks ties. `--top` is applied after filtering.

## Persistence

`--save-db` writes the full scan, before threshold filtering, to a SQLite table named `scans`. Each run deletes prior rows for the same root before inserting the new set. The database is an audit log, not a cache: the CLI does not read old rows during a report.

## Verification

Tests use temporary directories and in-memory assertions around `scan`, `select`, formatting, and `save_scan`. Run them with:

```sh
python -m unittest discover -s tests -v
```

The implementation imports only modules from the Python standard library.
