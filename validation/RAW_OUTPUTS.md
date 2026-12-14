# Raw run outputs outside git

Since 2026-12-14 (M1-082, operator ruling) git keeps the summaries of a run, and its bulky raw outputs are kept in a
data folder outside git, under the same relative paths. Git history was not rewritten.

- List: [raw-outputs.csv](raw-outputs.csv) with path, bytes, SHA-256 and a commit that still holds the file. 252 files, 80.5 MB.
- Folder: served at https://particlesimulation-data.review.lan.tuomovendelin.fi/ (local network only), followed by the path in the list.
- Rule for the move: time series, probe histories, frames and full run records (csv, csv.gz, json) above 100 kB whose
  result a summary, notes or plot in git already gives.

## Get files back

One file, from git history (COMMIT and PATH from the list):

```sh
git show COMMIT:PATH > PATH
```

All files of a run, from the folder. Each is checked against its SHA-256, and a file that differs is not overwritten:

```sh
python3 validation/raw_outputs.py restore validation/runs/M1-012/
```

Analysis scripts that read a moved file were not changed: restore the files of that run first, and those of any earlier
run it reads. Notes and records that name a moved file by its old path mean the file in this list. Do not commit restored files.

Tried on the command in [the M1-012 notes](runs/M1-012/NOTES.md): without the files `compare.py` stops with "No such file";
after the restore it runs and writes the same `comparison.json` as in git.

Check the folder and the history against the list (an optional argument names another copy of the folder):

```sh
python3 validation/raw_outputs.py check
```

## New runs

Put raw outputs above 100 kB in the data folder under the path they would have in the repository, and name each in the
run's record with its SHA-256. They were never in git, so they do not go in this list: the folder is their only copy.

## Kept in git, above 100 kB

- `summary.json` of M1-027, M1-028, M1-031, M1-058 and M1-079: summaries.
- 53 plots and pictures under `runs/`, and `data/leprince_2012/flow.png`.
- `review/runs/` was not part of this move.
