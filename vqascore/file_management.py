import json
import math
import os
import argparse
import urllib.request
import urllib.parse
from tqdm import tqdm
import concurrent.futures
import time


def split_data(input_file, num_gpus, output_dir):
    """Split input JSON file into chunks for each GPU"""
    with open(input_file, 'r') as f:
        data = json.load(f)

    total_items = len(data)
    chunk_size = math.ceil(total_items / num_gpus)

    print(f'[Info] Total items: {total_items}')
    print(f'[Info] Chunk size: {chunk_size}')

    # Create output directory if it doesn't exist
    os.makedirs(output_dir, exist_ok=True)

    chunk_files = []
    for gpu_id in range(num_gpus):
        start_idx = gpu_id * chunk_size
        end_idx = min((gpu_id + 1) * chunk_size, total_items)
        chunk = data[start_idx:end_idx]
        
        if chunk:  # Only create non-empty chunks
            chunk_file = os.path.join(output_dir, f'chunk_{gpu_id}.json')
            with open(chunk_file, 'w') as f:
                json.dump(chunk, f, indent=2)
            chunk_files.append(chunk_file)
            print(f'[Info] GPU {gpu_id}: {len(chunk)} items -> chunk_{gpu_id}.json')
        else:
            print(f'[Info] GPU {gpu_id}: 0 items (skipped)')
    
    return chunk_files


def merge_results(output_files, final_output, original_file=None):
    """Merge results from multiple GPU output files"""
    all_results = []
    total_processed = 0

    # Load original data if provided to restore original URLs
    original_url_map = {}
    if original_file and os.path.exists(original_file):
        with open(original_file, 'r') as f:
            original_data = json.load(f)
        
        # Create mapping from local path to original URL
        base_name = os.path.splitext(os.path.basename(original_file))[0]
        base_dir = os.path.dirname(original_file)
        
        for entry in original_data:
            video_url = entry['video']
            parsed_url = urllib.parse.urlparse(video_url)
            filename = os.path.basename(parsed_url.path)
            
            # Create mappings for different possible local path formats
            local_relative_path = os.path.join(base_name, filename)
            local_absolute_path = os.path.join(base_dir, base_name, filename)
            
            original_url_map[filename] = video_url
            original_url_map[local_relative_path] = video_url
            original_url_map[local_absolute_path] = video_url
        
        print(f"[Info] Loaded {len(original_data)} URL mappings from original file")

    for output_file in output_files:
        if os.path.exists(output_file):
            try:
                with open(output_file, 'r') as f:
                    results = json.load(f)
                
                if original_url_map:
                    for result in results:
                        local_path = result['video']
                        # Try different path formats to find the original URL
                        original_url = None
                        
                        if local_path in original_url_map:
                            original_url = original_url_map[local_path]
                        else:
                            filename = os.path.basename(local_path)
                            if filename in original_url_map:
                                original_url = original_url_map[filename]
                        
                        if original_url:
                            result['video'] = original_url
                        else:
                            print(f"[Warning] Could not find original URL for: {local_path}")
                
                all_results.extend(results)
                total_processed += len(results)
                print(f'[Info] Merged {len(results)} results from {os.path.basename(output_file)}')
            except Exception as e:
                print(f'[Warning] Failed to load {output_file}: {e}')
        else:
            print(f'[Warning] Output file not found: {output_file}')

    with open(final_output, 'w') as f:
        json.dump(all_results, f, indent=2)

    print(f'[Info] Total merged results: {total_processed}')
    if original_file:
        print(f'[Info] Restored original HuggingFace URLs in final output')
    return total_processed


def download_video(url, local_path, max_retries=3):
    """Download a single video with retry logic"""
    for attempt in range(max_retries):
        try:
            urllib.request.urlretrieve(url, local_path)
            return True
        except Exception as e:
            if attempt < max_retries - 1:
                print(f"[Warning] Download attempt {attempt + 1} failed for {url}: {e}. Retrying...")
                time.sleep(2 ** attempt)  # Exponential backoff
            else:
                print(f"[Error] Failed to download {url} after {max_retries} attempts: {e}")
                return False
    return False


def download_videos_and_update_json(input_file, video_dir, max_workers=8):
    """Download videos from URLs and create a new JSON with local paths"""
    with open(input_file, 'r') as f:
        data = json.load(f)
    
    os.makedirs(video_dir, exist_ok=True)
    
    download_tasks = []
    updated_data = []
    
    for entry in data:
        video_url = entry['video']
        parsed_url = urllib.parse.urlparse(video_url)
        filename = os.path.basename(parsed_url.path)
        local_video_path = os.path.join(video_dir, filename)
        
        updated_entry = entry.copy()
        updated_entry['video'] = local_video_path
        updated_data.append(updated_entry)
        
        # Add to download queue if file doesn't exist
        if not os.path.exists(local_video_path):
            download_tasks.append((video_url, local_video_path))
        else:
            print(f"[Info] Video already exists: {local_video_path}")
    
    if download_tasks:
        print(f"[Info] Downloading {len(download_tasks)} videos to {video_dir}...")
        successful_downloads = 0
        failed_downloads = 0
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_task = {
                executor.submit(download_video, url, local_path): (url, local_path)
                for url, local_path in download_tasks
            }
            
            for future in tqdm(concurrent.futures.as_completed(future_to_task), 
                             total=len(download_tasks), desc="Downloading videos"):
                url, local_path = future_to_task[future]
                try:
                    success = future.result()
                    if success:
                        successful_downloads += 1
                    else:
                        failed_downloads += 1
                except Exception as e:
                    print(f"[Error] Exception during download of {url}: {e}")
                    failed_downloads += 1
        
        print(f"[Info] Download completed: {successful_downloads} successful, {failed_downloads} failed")
    else:
        print("[Info] All videos already exist locally")
    
    base_name = os.path.splitext(input_file)[0]
    local_json_file = f"{base_name}_local.json"
    with open(local_json_file, 'w') as f:
        json.dump(updated_data, f, indent=2)
    
    print(f"[Info] Created local JSON file: {local_json_file}")
    return local_json_file


def create_local_json_file(input_file, video_dir):
    """Create a local JSON file with updated video paths (assumes videos already exist)"""
    with open(input_file, 'r') as f:
        data = json.load(f)
    
    updated_data = []
    missing_videos = []
    
    for entry in data:
        video_url = entry['video']
        parsed_url = urllib.parse.urlparse(video_url)
        filename = os.path.basename(parsed_url.path)
        local_video_path = os.path.join(video_dir, filename)
        
        updated_entry = entry.copy()
        updated_entry['video'] = local_video_path
        updated_data.append(updated_entry)
        
        if not os.path.exists(local_video_path):
            missing_videos.append(local_video_path)
    
    if missing_videos:
        print(f"[Warning] {len(missing_videos)} videos not found locally:")
        for path in missing_videos[:5]:  # Show first 5
            print(f"  {path}")
        if len(missing_videos) > 5:
            print(f"  ... and {len(missing_videos) - 5} more")
    
    base_name = os.path.splitext(input_file)[0]
    local_json_file = f"{base_name}_local.json"
    with open(local_json_file, 'w') as f:
        json.dump(updated_data, f, indent=2)
    
    print(f"[Info] Created local JSON file: {local_json_file}")
    print(f"[Info] Updated {len(updated_data)} entries with local video paths")
    return local_json_file


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["split", "merge", "download", "create_local_json"], help="Command to execute")
    parser.add_argument("--input_file", help="Input JSON file (for split/download/create_local_json command)")
    parser.add_argument("--num_gpus", type=int, help="Number of GPUs (for split command)")
    parser.add_argument("--output_dir", help="Output directory (for split command)")
    parser.add_argument("--video_dir", help="Video directory (for download/create_local_json command)")
    parser.add_argument("--max_workers", type=int, default=8, help="Max parallel downloads (for download command)")
    parser.add_argument("--output_files", nargs="+", help="List of output files to merge (for merge command)")
    parser.add_argument("--final_output", help="Final merged output file (for merge command)")
    parser.add_argument("--original_file", help="Original JSON file with HuggingFace URLs (for merge command)")
    
    args = parser.parse_args()
    
    if args.command == "split":
        if not all([args.input_file, args.num_gpus, args.output_dir]):
            print("Error: split command requires --input_file, --num_gpus, and --output_dir")
            exit(1)
        split_data(args.input_file, args.num_gpus, args.output_dir)
    
    elif args.command == "merge":
        if not all([args.output_files, args.final_output]):
            print("Error: merge command requires --output_files and --final_output")
            exit(1)
        merge_results(args.output_files, args.final_output, args.original_file)
    
    elif args.command == "download":
        if not all([args.input_file, args.video_dir]):
            print("Error: download command requires --input_file and --video_dir")
            exit(1)
        download_videos_and_update_json(args.input_file, args.video_dir, args.max_workers)
    
    elif args.command == "create_local_json":
        if not all([args.input_file, args.video_dir]):
            print("Error: create_local_json command requires --input_file and --video_dir")
            exit(1)
        create_local_json_file(args.input_file, args.video_dir)