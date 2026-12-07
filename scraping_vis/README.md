# scraping_vis

A local dashboard for going through scraped and scored clips. It's a plain
Python HTTP server plus one big vanilla-JS page, with no build step.

What it does:

- shows everything under `downloads/<category>/<concept>/...` with generated
  thumbnails (ffmpeg, from local files or remote URLs)
- loads VQAScore output and sorts clips by score
- quick yes/no labeling with keyboard navigation, stars and bookmarks
- per-score-range true-positive rate, so you can see how far down the
  ranking the real positives go
- exports the clips labeled "yes" to JSON

## Running it

```bash
pip install -r requirements.txt
brew install ffmpeg            # optional, otherwise you get placeholder thumbnails
python start_all.py            # file watcher + server, opens the browser
# or just the server:
python serve.py                # http://localhost:8000 (8001 if 8000 is taken)
```

`file_monitor.py` watches `downloads/` and rewrites `scraped-data.json`
whenever clips are added. `serve.py` merges that with any scored JSON it
finds under `downloads/`, meaning a file with a `results` list where each
entry has `video`, `label`, `question` and `score`. `vqascore/score.py`
writes a bare list of those entries, so wrap it as `{"results": [...]}`.

Labels are saved through `/api/labels` and exported through
`/api/export-labels`.

## Downloaders

Two scripts take JSON files of video metadata (one file with `--path`, or a
whole folder with `--folder`) and fetch the actual videos into `video_data/`:

```bash
python download_adobe_videos.py --folder exports/ --delay 1.0
python download_huggingface_videos.py --path exports/dolly_zoom.json
```

The Adobe one reuses a browser login unless you pass `--no-auth`.
