# PizzaDeck

A ShotDeck-style browser for a local folder of clips and GIFs. I used it to
look through the finished reference sets (lighting setups, camera moves) by
category instead of digging through Finder.

It's a static single-page app plus a small Python script that scans
`downloads/` and writes the folder tree to
`assets/data/directory-structure.json`. Python's standard library is all it
needs. There's no Node or build step.

## Running it

```bash
mkdir -p downloads/lighting/front_light      # nest folders however you want
cp some_clips/*.gif downloads/lighting/front_light/
python3 start_all.py --server --port 8000
```

Then open http://localhost:8000. `python3 start_all.py` without `--server`
just regenerates the JSON. `--downloads-path` points it at another folder.
Rerun it after adding files.

Supported files: gif, mp4, webm, mov, avi, mkv, jpg/jpeg, png.

## Layout

```
start_all.py            scan downloads/ and optionally serve (SPA fallback to index.html)
directory_scanner.py    the scanner on its own
index.html, explore.html
assets/js/router.js            tiny client-side router
assets/js/content-scanner.js   folder tree -> category hierarchy + flat list of items
assets/js/data-service.js      loading, filtering, search
assets/js/app.js               rendering and events
assets/js/script.js            view-mode buttons, collapsible sidebar
assets/css/style.css
```

The Explore page builds its sidebar from the folder hierarchy and has grid,
rows, list and shuffle views. Search matches titles, descriptions and tags.

## Caveats

- Paths are absolute (`/assets/...`, `/downloads/...`), so hosting under a
  subpath needs a `<base href>` or edits in `content-scanner.js`.
- Opening `index.html` straight from disk won't work because `fetch` is
  blocked on `file://`. Use the server.
- The `/category/...` routes (front light, side light, etc.) are hardcoded
  in `app.js`, and their folder mapping lives in `getVideosFromCategory` in
  `data-service.js`.
