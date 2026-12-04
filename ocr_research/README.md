# OCR research

The experiments behind the date recognition in `server/ocr/`: a labelled set of expiry date
photos and a benchmark. Nothing here runs in production.

- `dataset/` holds the 100 photos, downscaled to 1600 px width to keep the repository small.
  The originals were 4608×2592 (`collect_data.py`).
- `collect_data.py` takes photos into `dataset/`.
- `benchmark.py` runs the OCR on every photo and prints the accuracy per tag and the median time.
- `copy_failed.py` copies the photos it got wrong into `unsuccessful_parse/`.

```bash
./deploy.sh research                                            # on the PC
cd ~/expiry_cam && .venv/bin/python ocr_research/benchmark.py   # on the Pi 5
```

## Dataset

File name: `<number>_<tags>_frame_<DD-MM-YYYY>_<time>.jpg`. The date in the name is the expected
answer (`00` = no day, `0000` = no year). The tags describe what makes the photo hard; a photo
can have several, so the counts below add up to more than 100.

## Best result

| | Full size (4608 px) | In the repo (1600 px) |
|---|---|---|
| Correct | **70/100** | **68/100** |
| Median time on the Pi 5 | 3.4 s | 3.3 s |

| Tag | Meaning | Full size | In the repo |
|---|---|---|---|
| `curv` | date on a curved surface | 3/3 | 3/3 |
| `norm` | ideal photo | 8/9 | 8/9 |
| `vert` | written vertically | 5/8 | 6/8 |
| `inv` | upside down | 20/31 | 19/31 |
| `diag` | written diagonally | 37/58 | 34/58 |
| `dot` | dot-matrix print | 27/43 | 25/43 |
| `blur` | blurred, bad focus | 10/16 | 10/16 |
| `lowc` | low contrast | 9/15 | 8/15 |
| `glare` | glare, too bright | 3/12 | 2/12 |

The full-size photos do slightly better, mostly on diagonal and dot-matrix dates. Glare is the
hardest case; a polarizing filter on the lens helps more than a lower exposure.