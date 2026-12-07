#!/usr/bin/env python3
import argparse
import json
import logging
import re
import sys
import time
from pathlib import Path
from typing import List, Optional

# so we can import adobe_stock_scraper from the repo root
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# reuse the scraper's session/headers/download code, but call download_video
# directly per id instead of going through scrape_and_download
from adobe_stock_scraper import AdobeStockScraper


def extract_asset_id(token: str) -> Optional[str]:
    """
    Extract the Adobe Stock asset ID (8+ digits) from a URL or raw token.
    Returns None if not found.
    """
    token = token.strip()
    if not token:
        return None

    # If the whole token is digits and length >= 8, treat as the ID
    if token.isdigit() and len(token) >= 8:
        return token

    m = re.search(r"asset_id=(\d{8,})", token)
    if m:
        return m.group(1)

    # Try to find an 8+ digit run anywhere (end or path segments)
    m = re.search(r"(?:/|=)(\d{8,})(?:[/?&]|$)", token)
    if m:
        return m.group(1)

    # Fallback: any 8+ digit number in the string
    m = re.search(r"(\d{8,})", token)
    if m:
        return m.group(1)

    return None


def load_lines_from_file(file_path: Path) -> List[str]:
    if not file_path.exists():
        raise FileNotFoundError(f"URLs file not found: {file_path}")
    with open(file_path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Download Adobe Stock videos from URLs or asset IDs using cookies")
    parser.add_argument("--urls-file", type=str, help="Path to a text file containing one URL or asset_id per line")
    parser.add_argument("--url", action="append", help="Provide one or more URLs/asset IDs directly; can repeat")
    parser.add_argument("--output", type=str, required=True, help="Absolute or relative path to output directory")
    parser.add_argument("--cookies", type=str, required=True, help="Path to adobe_stock_cookies.json to use")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay between downloads in seconds (default: 1.0)")
    parser.add_argument("--max", dest="max_items", type=int, default=None, help="Optional cap on number of items to download")

    args = parser.parse_args()

    output_dir = Path(args.output).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    tokens: List[str] = []
    if args.urls_file:
        tokens.extend(load_lines_from_file(Path(args.urls_file).expanduser()))
    if args.url:
        tokens.extend(args.url)

    if not tokens:
        print("No URLs or asset IDs provided. Use --urls-file or --url.")
        return 2

    asset_ids: List[str] = []
    seen = set()
    for t in tokens:
        asset_id = extract_asset_id(t)
        if asset_id and asset_id not in seen:
            seen.add(asset_id)
            asset_ids.append(asset_id)

    if not asset_ids:
        print("Could not extract any asset IDs from input.")
        return 3

    if args.max_items is not None and args.max_items > 0:
        asset_ids = asset_ids[: args.max_items]

    # Set up scraper without auto-auth so we can point it at the provided cookies path
    scraper = AdobeStockScraper(download_dir=str(output_dir), delay=args.delay, use_auth=False, query="manual")
    scraper.cookies_file = Path(args.cookies).expanduser().resolve()

    if not scraper.load_cookies():
        print(f"Warning: Failed to load cookies from {scraper.cookies_file}. Requests may be unauthorized.")

    # Preload existing IDs to avoid duplicate downloads
    scraper.load_existing_video_ids(output_dir)

    print(f"\n{'='*60}")
    print(f"Downloading {len(asset_ids)} Adobe Stock videos → {output_dir}")
    print(f"Using cookies: {scraper.cookies_file}")
    print(f"{'='*60}")

    success_count = 0
    for idx, asset_id in enumerate(asset_ids, start=1):
        video_data = {
            "id": asset_id,
            "title": f"Adobe_Stock_Video_{asset_id}",
            "preview_url": f"https://stock.adobe.com/Download/Watermarked/{asset_id}",
            "comp_url": f"https://stock.adobe.com/Download/Watermarked/{asset_id}",
            "description": "",
            "tags": [],
        }
        ok, filename = scraper.download_video(video_data, index=idx)
        if ok:
            success_count += 1
        time.sleep(args.delay)

    print(f"\n{'='*60}")
    print(f"Done. Successfully downloaded: {success_count}/{len(asset_ids)}")
    print(f"Saved to: {output_dir}")
    print(f"{'='*60}")
    return 0 if success_count > 0 else 4


if __name__ == "__main__":
    raise SystemExit(main())