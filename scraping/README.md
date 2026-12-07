# scraping

Adobe Stock scraper plus a couple of helpers around it.

- `adobe_stock_scraper.py` searches Adobe Stock and either downloads the
  watermarked preview clips or writes their metadata to JSON.
- `commands/download_from_urls.py` downloads specific assets by URL or id
  using saved cookies.
- `read_metadata.py` prints what's in a download folder (or lists all of them).
- `clipscore/video_filter.py` and `video_filter_m4.py` rank downloaded clips
  by CLIP similarity to a text prompt. The m4 one runs on Apple Silicon (MPS).

`examples/query_metadata.json` is what the scraper writes next to a batch of
downloads.

## Setup

```bash
pip install -r requirements.txt
brew install ffmpeg chromedriver        # macOS
python linux_webdriver_install.py       # Linux, installs Chrome + chromedriver
```

For CLIP filtering you also need torch and CLIP:

```bash
pip install torch torchvision
pip install git+https://github.com/openai/CLIP.git pillow opencv-python scikit-learn
```

## Scraping

```bash
python adobe_stock_scraper.py --query "nature landscape" --count 10
```

The first run opens Chrome so you can log in, then saves cookies to
`adobe_stock_cookies.json` (gitignored). `--no-login` skips that, but you'll
get 401s on some assets.

Useful flags:

- `--sample-from N` search N results and randomly pick `--count` of them,
  so you don't just get the top of the ranking every time
- `--max-size 15M`, `--min-duration 5`, `--max-duration 30`
- `--exclude-titles "logo" "watermark"` (case-insensitive, repeatable)
- `--exclude-ai-generated` / `--only-ai-generated` based on Adobe's
  "Generated with AI" tag
- `--json-output --intended-label "Urban"` write metadata only, no downloads
- `--max-pages`, `--start` for paging through very large queries
- `--debug-html` dump the parsed pages to `debug_html/` when the selectors break

Clips are saved by Adobe asset id, and ids are checked against everything
already on disk and in previous metadata/JSON files, so you can rerun the same
query to top a folder up without duplicates.

JSON mode writes:

```json
{
  "Intended Label": {
    "Query Used": [
      { "id": "12345678", "caption": "...", "url": "..." }
    ]
  }
}
```

`commands/scrape.md` and `commands/video_filter.md` are the commands I
actually ran.

## Downloading specific assets

```bash
python commands/download_from_urls.py --urls-file urls.txt --output downloads/manual
python commands/download_from_urls.py --url https://stock.adobe.com/video/x/12345678 --url 87654321
```

## CLIP filtering

```bash
python clipscore/video_filter_m4.py --source_dir downloads --query "slow motion" --top_k 5 --output_dir filtered
python clipscore/video_filter.py     --source_dir downloads --query "slow motion" --top_k 5 --output_dir filtered
```

The top matches get copied into `filtered/` with a JSON of scores.

## When things break

- Chrome and chromedriver versions have to match.
- Adobe changes its markup now and then. Run with `--debug-html` and look at
  what the page actually contains.
