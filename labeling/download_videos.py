#!/usr/bin/env python3
"""
Video Downloader Script

This script downloads all videos from a JSON file containing video metadata.
Each video is downloaded to a 'downloads' directory with a sanitized filename.
"""

import json
import os
import re
import sys
import argparse
from pathlib import Path
from urllib.parse import urlparse
import requests
from tqdm import tqdm

def sanitize_filename(filename):
    """
    Sanitize a filename by removing/replacing invalid characters.
    
    Args:
        filename (str): The original filename
        
    Returns:
        str: Sanitized filename safe for filesystem
    """
    filename = re.sub(r'[<>:"/\\|?*]', '_', filename)
    
    filename = filename.strip('. ')
    
    # Limit length to avoid filesystem issues
    if len(filename) > 200:
        filename = filename[:200]
    
    # Ensure it ends with .mp4
    if not filename.endswith('.mp4'):
        filename += '.mp4'
    
    return filename

def download_video(url, filepath, timeout=30):
    """
    Download a video from URL to filepath with progress tracking.
    
    Args:
        url (str): The video URL to download
        filepath (str): Where to save the video
        timeout (int): Request timeout in seconds
        
    Returns:
        bool: True if download successful, False otherwise
    """
    try:
        # Stream the download to handle large files
        response = requests.get(url, stream=True, timeout=timeout)
        response.raise_for_status()
        
        total_size = int(response.headers.get('content-length', 0))
        
        with open(filepath, 'wb') as f:
            with tqdm(total=total_size, unit='B', unit_scale=True, 
                     desc=os.path.basename(filepath)) as pbar:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        pbar.update(len(chunk))
        
        return True
        
    except requests.exceptions.RequestException as e:
        print(f"Error downloading {url}: {e}")
        return False
    except Exception as e:
        print(f"Unexpected error downloading {url}: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description='Download videos from JSON metadata file')
    parser.add_argument('json_file', nargs='?', default='Ground Truth Export.json',
                       help='Path to JSON file (default: Ground Truth Export.json)')
    parser.add_argument('--output-dir', '-o', default='downloads',
                       help='Output directory for downloads (default: downloads)')
    parser.add_argument('--skip-existing', '-s', action='store_true',
                       help='Skip downloading if file already exists')
    parser.add_argument('--label', type=str, default=None,
                       help='Only download videos where any answer value matches this label (case-insensitive)')
    
    args = parser.parse_args()
    
    if not os.path.exists(args.json_file):
        print(f"Error: JSON file '{args.json_file}' not found!")
        sys.exit(1)
    
    output_dir = Path(args.output_dir)
    output_dir.mkdir(exist_ok=True)
    
    print(f"Loading video metadata from '{args.json_file}'...")
    
    try:
        with open(args.json_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON file: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Error reading file: {e}")
        sys.exit(1)
    
    if not isinstance(data, list):
        print("Error: JSON file should contain a list of video objects")
        sys.exit(1)

    if args.label is not None:
        label_lower = args.label.lower()
        filtered_data = []
        for video_data in data:
            answers = video_data.get('answers', {})
            if isinstance(answers, dict):
                if any(str(v).lower() == label_lower for v in answers.values()):
                    filtered_data.append(video_data)
            else:
                print(f"Warning: Skipping video with missing or invalid 'answers' field: {video_data.get('video_uid', '[no uid]')}")
        print(f"Label filter: '{args.label}' - {len(filtered_data)} videos matched out of {len(data)} total.")
        if not filtered_data:
            print("No videos matched the label. Exiting.")
            sys.exit(0)
        data = filtered_data
    
    print(f"Found {len(data)} videos to download")
    print(f"Downloading to: {output_dir.absolute()}")
    print()
    
    successful_downloads = 0
    failed_downloads = 0
    skipped_downloads = 0
    
    for i, video_data in enumerate(data, 1):
        video_uid = video_data.get('video_uid', '')
        url = video_data.get('url', '')
        
        if not video_uid or not url:
            print(f"Warning: Skipping video {i} - missing video_uid or url")
            failed_downloads += 1
            continue
        
        filename = sanitize_filename(video_uid)
        filepath = output_dir / filename
        
        if filepath.exists() and args.skip_existing:
            print(f"Skipping {filename} (already exists)")
            skipped_downloads += 1
            continue
        
        print(f"[{i}/{len(data)}] Downloading: {filename}")
        
        if download_video(url, filepath):
            successful_downloads += 1
            print(f"Successfully downloaded: {filename}")
        else:
            failed_downloads += 1
            if filepath.exists():
                filepath.unlink()
        
        print()  # Empty line for readability
    
    print("=" * 50)
    print("DOWNLOAD SUMMARY")
    print("=" * 50)
    print(f"Total videos processed: {len(data)}")
    print(f"Successfully downloaded: {successful_downloads}")
    print(f"Failed downloads: {failed_downloads}")
    print(f"Skipped (already exists): {skipped_downloads}")
    print(f"Download location: {output_dir.absolute()}")
    
    if failed_downloads > 0:
        print(f"\n{failed_downloads} downloads failed. Check the error messages above.")
        sys.exit(1)
    else:
        print(f"\nAll downloads completed successfully!")

if __name__ == "__main__":
    main() 