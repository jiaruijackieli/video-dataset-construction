import os
import sys
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from scenedetect import detect, AdaptiveDetector, split_video_ffmpeg
import multiprocessing

VIDEO_EXTENSIONS = {'.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm'}

def is_video_file(filename):
    return os.path.splitext(filename)[1].lower() in VIDEO_EXTENSIONS

def process_video_parallel(args):
    """Process a single video file - designed for parallel execution"""
    video_path, output_dir, gpu_id = args
    
    try:
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        print(f"Processing '{video_path}' on worker {gpu_id}...")
        
        
        scene_list = detect(video_path, AdaptiveDetector())
        if not scene_list:
            print(f"No scenes detected in '{video_path}'. Skipping.")
            return f"SKIP: {video_path}"
        
        # PySceneDetect is CPU only, the speedup comes from running videos in parallel
        split_video_ffmpeg(
            video_path, 
            scene_list, 
            output_dir=output_dir, 
            show_progress=False  # Disable progress for parallel execution
        )
        
        print(f"Finished splitting '{video_path}' into {len(scene_list)} clips on worker {gpu_id}.")
        return f"SUCCESS: {video_path} -> {len(scene_list)} clips"
        
    except Exception as e:
        error_msg = f"Error processing '{video_path}': {e}"
        print(error_msg)
        return f"ERROR: {video_path} - {str(e)}"

def process_video(video_path, output_dir):
    """Legacy function for single video processing"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    print(f"Processing '{video_path}'...")
    scene_list = detect(video_path, AdaptiveDetector())
    if not scene_list:
        print(f"No scenes detected in '{video_path}'. Skipping.")
        return
    split_video_ffmpeg(video_path, scene_list, output_dir=output_dir, show_progress=True)
    print(f"Finished splitting '{video_path}' into {len(scene_list)} clips.")

def main():
    parser = argparse.ArgumentParser(description="Split all videos in a directory into scene clips using PySceneDetect with parallel processing.")
    parser.add_argument('input_dir', help='Directory containing video files to process')
    parser.add_argument('--workers', type=int, default=8, help='Number of parallel workers (default: 8 for 8 GPUs)')
    parser.add_argument('--no-parallel', action='store_true', help='Disable parallel processing and use sequential mode')
    args = parser.parse_args()

    input_dir = args.input_dir
    if not os.path.isdir(input_dir):
        print(f"Error: '{input_dir}' is not a valid directory.")
        sys.exit(1)

    files = os.listdir(input_dir)
    video_files = [f for f in files if is_video_file(f)]
    if not video_files:
        print(f"No video files found in '{input_dir}'.")
        sys.exit(0)

    print(f"Found {len(video_files)} video files to process.")
    
    if args.no_parallel:
        print("Using sequential processing mode...")
        for filename in video_files:
            video_path = os.path.join(input_dir, filename)
            base_name = os.path.splitext(filename)[0]
            output_dir = os.path.join(input_dir, base_name)
            try:
                process_video(video_path, output_dir)
            except Exception as e:
                print(f"Error processing '{filename}': {e}")
    else:
        print(f"Using parallel processing with {args.workers} workers...")
        
        parallel_args = []
        for i, filename in enumerate(video_files):
            video_path = os.path.join(input_dir, filename)
            base_name = os.path.splitext(filename)[0]
            output_dir = os.path.join(input_dir, base_name)
            gpu_id = i % args.workers  # Distribute across available GPUs
            parallel_args.append((video_path, output_dir, gpu_id))
        
        results = []
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            future_to_video = {
                executor.submit(process_video_parallel, args): args[0] 
                for args in parallel_args
            }
            
            for future in as_completed(future_to_video):
                video_path = future_to_video[future]
                try:
                    result = future.result()
                    results.append(result)
                    print(f"Completed: {result}")
                except Exception as e:
                    error_msg = f"Exception occurred processing {video_path}: {e}"
                    print(error_msg)
                    results.append(f"EXCEPTION: {video_path} - {str(e)}")
        
        print(f"\nProcessing complete! Summary:")
        print(f"Total videos: {len(video_files)}")
        print(f"Successful: {len([r for r in results if r.startswith('SUCCESS')])}")
        print(f"Errors: {len([r for r in results if r.startswith('ERROR')])}")
        print(f"Skipped: {len([r for r in results if r.startswith('SKIP')])}")

if __name__ == '__main__':
    main()