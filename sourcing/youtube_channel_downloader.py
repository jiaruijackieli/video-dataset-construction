#!/usr/bin/env python3
"""
YouTube Channel Video Downloader

This script downloads all videos from any YouTube channel or playlist.
Supports various output formats and quality options.
"""

import os
import sys
import argparse
import subprocess
import json
import logging
import threading
import concurrent.futures
from pathlib import Path
from typing import Optional, List, Dict, Any
from queue import Queue


class YouTubeChannelDownloader:
    def __init__(self, output_dir: str = "downloads", verbose: bool = False):
        """
        Initialize the YouTube channel downloader.
        
        Args:
            output_dir: Directory where videos will be saved
            verbose: Enable verbose logging
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        self.verbose = verbose
        self._setup_logging()
        self.log_lock = threading.Lock()
        self.download_queue = Queue()
        
    def _setup_logging(self):
        """Setup logging configuration based on verbose flag."""
        self.logger = logging.getLogger('YouTubeDownloader')
        self.logger.setLevel(logging.DEBUG if self.verbose else logging.INFO)
        
        self.logger.handlers.clear()
        
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG if self.verbose else logging.INFO)
        
        if self.verbose:
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
        else:
            formatter = logging.Formatter('%(message)s')
        
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
    def _thread_safe_log(self, level: str, message: str):
        """Thread-safe logging method."""
        with self.log_lock:
            if level == 'info':
                self.logger.info(message)
            elif level == 'error':
                self.logger.error(message)
            elif level == 'warning':
                self.logger.warning(message)
            elif level == 'debug':
                self.logger.debug(message)
    
    def is_playlist_url(self, url: str) -> bool:
        """Check if URL is a YouTube playlist."""
        return 'playlist?list=' in url or '&list=' in url
    
    def check_yt_dlp_installed(self) -> bool:
        """Check if yt-dlp is installed and accessible."""
        try:
            result = subprocess.run(['yt-dlp', '--version'], 
                                  capture_output=True, text=True, check=True)
            version = result.stdout.strip()
            self.logger.info(f"yt-dlp version: {version}")
            if self.verbose:
                self.logger.debug(f"yt-dlp version check completed successfully")
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            self.logger.error("yt-dlp not found. Please install it first:")
            self.logger.error("  pip install yt-dlp")
            return False
    
    def get_channel_info(self, channel_url: str) -> Optional[Dict[str, Any]]:
        """
        Get information about the YouTube channel.
        
        Args:
            channel_url: URL of the YouTube channel
            
        Returns:
            Dictionary containing channel information or None if failed
        """
        self.logger.info("Fetching channel information...")
        if self.verbose:
            self.logger.debug(f"Channel URL: {channel_url}")
            
        try:
            cmd = [
                'yt-dlp',
                '--cookies-from-browser', 'chrome',
                '--dump-json',
                '--flat-playlist',
                '--playlist-items', '1-10',  # Get first 10 videos for channel info
                channel_url
            ]
            
            if self.verbose:
                self.logger.debug(f"Running command: {' '.join(cmd)}")
            
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            videos = result.stdout.strip().split('\n')
            
            if self.verbose:
                self.logger.debug(f"Found {len(videos)} video entries")
            
            if not videos or videos[0] == '':
                self.logger.warning("No videos found in channel.")
                return None
                
            first_video = json.loads(videos[0])
            
            if self.verbose:
                self.logger.debug(f"First video data keys: {list(first_video.keys())}")
            
            channel_name = None
            if 'channel' in first_video and first_video['channel']:
                channel_name = first_video['channel']
                if self.verbose:
                    self.logger.debug(f"Using 'channel' field: {channel_name}")
            elif 'uploader' in first_video and first_video['uploader']:
                channel_name = first_video['uploader']
                if self.verbose:
                    self.logger.debug(f"Using 'uploader' field: {channel_name}")
            elif 'channel_id' in first_video and first_video['channel_id']:
                channel_name = f"Channel_{first_video['channel_id']}"
                if self.verbose:
                    self.logger.debug(f"Using channel_id: {channel_name}")
            else:
                if '/@' in channel_url:
                    channel_name = channel_url.split('/@')[-1].split('/')[0]
                elif '/channel/' in channel_url:
                    channel_name = f"Channel_{channel_url.split('/channel/')[-1].split('/')[0]}"
                else:
                    channel_name = "Unknown Channel"
                if self.verbose:
                    self.logger.debug(f"Extracted from URL: {channel_name}")
            
            channel_info = {
                'channel_name': channel_name,
                'channel_url': channel_url,
                'total_videos': len(videos),
                'videos': videos
            }
            
            self.logger.info(f"Channel info retrieved successfully")
            if self.verbose:
                self.logger.debug(f"Channel info: {channel_info}")
            
            return channel_info
            
        except subprocess.CalledProcessError as e:
            self.logger.error(f"Error getting channel info: {e}")
            if self.verbose:
                self.logger.error(f"Error output: {e.stderr}")
            return None
        except json.JSONDecodeError as e:
            self.logger.error(f"Error parsing channel data: {e}")
            return None
    
    def get_playlist_info(self, playlist_url: str) -> Optional[Dict[str, Any]]:
        """
        Get information about the YouTube playlist.
        
        Args:
            playlist_url: URL of the YouTube playlist
            
        Returns:
            Dictionary containing playlist information or None if failed
        """
        self.logger.info("Fetching playlist information...")
        if self.verbose:
            self.logger.debug(f"Playlist URL: {playlist_url}")
            
        try:
            cmd = [
                'yt-dlp',
                '--cookies-from-browser', 'chrome',
                '--dump-json',
                '--flat-playlist',
                '--playlist-items', '1-10',  # Get first 10 videos for playlist info
                playlist_url
            ]
            
            if self.verbose:
                self.logger.debug(f"Running command: {' '.join(cmd)}")
            
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            videos = result.stdout.strip().split('\n')
            
            if self.verbose:
                self.logger.debug(f"Found {len(videos)} video entries")
            
            if not videos or videos[0] == '':
                self.logger.warning("No videos found in playlist.")
                return None
                
            first_video = json.loads(videos[0])
            
            if self.verbose:
                self.logger.debug(f"First video data keys: {list(first_video.keys())}")
            
            playlist_title = None
            if 'playlist_title' in first_video and first_video['playlist_title']:
                playlist_title = first_video['playlist_title']
                if self.verbose:
                    self.logger.debug(f"Using 'playlist_title' field: {playlist_title}")
            elif 'playlist' in first_video and first_video['playlist']:
                playlist_title = first_video['playlist']
                if self.verbose:
                    self.logger.debug(f"Using 'playlist' field: {playlist_title}")
            else:
                if 'playlist?list=' in playlist_url:
                    playlist_id = playlist_url.split('playlist?list=')[-1].split('&')[0]
                    playlist_title = f"Playlist_{playlist_id}"
                elif '&list=' in playlist_url:
                    playlist_id = playlist_url.split('&list=')[-1].split('&')[0]
                    playlist_title = f"Playlist_{playlist_id}"
                else:
                    playlist_title = "Unknown Playlist"
                if self.verbose:
                    self.logger.debug(f"Extracted from URL: {playlist_title}")
            
            playlist_info = {
                'playlist_title': playlist_title,
                'playlist_url': playlist_url,
                'total_videos': len(videos),
                'videos': videos
            }
            
            self.logger.info(f"Playlist info retrieved successfully")
            if self.verbose:
                self.logger.debug(f"Playlist info: {playlist_info}")
            
            return playlist_info
            
        except subprocess.CalledProcessError as e:
            self.logger.error(f"Error getting playlist info: {e}")
            if self.verbose:
                self.logger.error(f"Error output: {e.stderr}")
            return None
        except json.JSONDecodeError as e:
            self.logger.error(f"Error parsing playlist data: {e}")
            return None
    
    def get_video_urls_from_channel(self, channel_url: str, limit: Optional[int] = None, start_from: int = 1) -> List[str]:
        """
        Extract video URLs from a YouTube channel.
        
        Args:
            channel_url: URL of the YouTube channel
            limit: Maximum number of videos to get
            start_from: Start from this video number (1-indexed)
            
        Returns:
            List of video URLs
        """
        self._thread_safe_log('info', "Extracting video URLs from channel...")
        
        try:
            cmd = [
                'yt-dlp',
                '--cookies-from-browser', 'chrome',
                '--flat-playlist',
                '--get-id',
                '--playlist-start', str(start_from)
            ]
            
            if limit:
                cmd.extend(['--playlist-end', str(start_from + limit - 1)])
            
            cmd.append(channel_url)
            
            if self.verbose:
                self._thread_safe_log('debug', f"Running command: {' '.join(cmd)}")
            
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            video_ids = result.stdout.strip().split('\n')
            
            video_ids = [vid for vid in video_ids if vid.strip()]
            
            video_urls = [f"https://www.youtube.com/watch?v={vid}" for vid in video_ids]
            
            self._thread_safe_log('info', f"Found {len(video_urls)} videos")
            if self.verbose:
                self._thread_safe_log('debug', f"Video URLs: {video_urls[:3]}...")  # Show first 3 URLs
            
            return video_urls
            
        except subprocess.CalledProcessError as e:
            self._thread_safe_log('error', f"Error extracting video URLs: {e}")
            if self.verbose:
                self._thread_safe_log('error', f"Error output: {e.stderr}")
            return []
        except Exception as e:
            self._thread_safe_log('error', f"Unexpected error extracting video URLs: {e}")
            return []
    
    def get_video_urls_from_playlist(self, playlist_url: str, limit: Optional[int] = None, start_from: int = 1) -> List[str]:
        """
        Extract video URLs from a YouTube playlist.
        
        Args:
            playlist_url: URL of the YouTube playlist
            limit: Maximum number of videos to get
            start_from: Start from this video number (1-indexed)
            
        Returns:
            List of video URLs
        """
        self._thread_safe_log('info', "Extracting video URLs from playlist...")
        
        try:
            cmd = [
                'yt-dlp',
                '--cookies-from-browser', 'chrome',
                '--flat-playlist',
                '--get-id',
                '--playlist-start', str(start_from)
            ]
            
            if limit:
                cmd.extend(['--playlist-end', str(start_from + limit - 1)])
            
            cmd.append(playlist_url)
            
            if self.verbose:
                self._thread_safe_log('debug', f"Running command: {' '.join(cmd)}")
            
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            video_ids = result.stdout.strip().split('\n')
            
            video_ids = [vid for vid in video_ids if vid.strip()]
            
            video_urls = [f"https://www.youtube.com/watch?v={vid}" for vid in video_ids]
            
            self._thread_safe_log('info', f"Found {len(video_urls)} videos")
            if self.verbose:
                self._thread_safe_log('debug', f"Video URLs: {video_urls[:3]}...")  # Show first 3 URLs
            
            return video_urls
            
        except subprocess.CalledProcessError as e:
            self._thread_safe_log('error', f"Error extracting video URLs: {e}")
            if self.verbose:
                self._thread_safe_log('error', f"Error output: {e.stderr}")
            return []
        except Exception as e:
            self._thread_safe_log('error', f"Unexpected error extracting video URLs: {e}")
            return []
    
    def download_videos(self, 
                       url: str, 
                       quality: str = 'best',
                       format: str = 'mp4',
                       audio_only: bool = False,
                       limit: Optional[int] = None,
                       start_from: int = 1,
                       threads: int = 1) -> bool:
        """
        Download all videos from a YouTube channel or playlist.
        
        Args:
            url: URL of the YouTube channel or playlist
            quality: Video quality (best, worst, 720p, 1080p, 4k, etc.)
            format: Output format (mp4, webm, etc.)
            audio_only: Download audio only
            limit: Maximum number of videos to download
            start_from: Start downloading from this video number (1-indexed)
            threads: Number of concurrent download threads (default: 1)
            
        Returns:
            True if successful, False otherwise
        """
        if not self.check_yt_dlp_installed():
            return False
        
        # Determine if URL is a playlist or channel
        is_playlist = self.is_playlist_url(url)
        
        if is_playlist:
            info = self.get_playlist_info(url)
            if info:
                playlist_title = info['playlist_title']
                total_videos = info['total_videos']
                self.logger.info(f"\nPlaylist: {playlist_title}")
                self.logger.info(f"Total videos: {total_videos}")
            else:
                if 'playlist?list=' in url:
                    playlist_id = url.split('playlist?list=')[-1].split('&')[0]
                    playlist_title = f"Playlist_{playlist_id}"
                elif '&list=' in url:
                    playlist_id = url.split('&list=')[-1].split('&')[0]
                    playlist_title = f"Playlist_{playlist_id}"
                else:
                    playlist_title = "Unknown_Playlist"
                self.logger.info(f"\nPlaylist: {playlist_title} (fallback)")
                self.logger.info(f"Total videos: Unknown")
        else:
            info = self.get_channel_info(url)
            if info:
                channel_name = info['channel_name']
                total_videos = info['total_videos']
                self.logger.info(f"\nChannel: {channel_name}")
                self.logger.info(f"Total videos: {total_videos}")
            else:
                if '/@' in url:
                    channel_name = url.split('/@')[-1].split('/')[0]
                elif '/channel/' in url:
                    channel_name = f"Channel_{url.split('/channel/')[-1].split('/')[0]}"
                else:
                    channel_name = "Unknown_Channel"
                self.logger.info(f"\nChannel: {channel_name} (fallback)")
                self.logger.info(f"Total videos: Unknown")
            
        self.logger.info(f"Output directory: {self.output_dir}")
        self.logger.info(f"Quality setting: {quality}")
        self.logger.info(f"Threads: {threads}")
        
        if self.verbose:
            self.logger.debug(f"Format: {format}")
            self.logger.debug(f"Audio only: {audio_only}")
            self.logger.debug(f"Limit: {limit}")
            self.logger.debug(f"Start from: {start_from}")
            self.logger.debug(f"Is playlist: {is_playlist}")
        
        if is_playlist:
            dir_name = playlist_title
        else:
            dir_name = channel_name
        save_dir = self.output_dir / self._sanitize_filename(dir_name)
        save_dir.mkdir(exist_ok=True)
        
        if self.verbose:
            self.logger.debug(f"Save directory: {save_dir}")
        
        # Use concurrent downloads if threads > 1
        if threads > 1:
            self.logger.info(f"Using concurrent downloads with {threads} threads")
            
            if is_playlist:
                video_urls = self.get_video_urls_from_playlist(url, limit, start_from)
            else:
                video_urls = self.get_video_urls_from_channel(url, limit, start_from)
            
            if not video_urls:
                self.logger.error("No videos found to download")
                return False
            
            return self.download_videos_concurrent(
                video_urls, save_dir, quality, format, audio_only, threads
            )
        else:
            self.logger.info(f"Using sequential download (single thread)")
            
            cmd = [
                'yt-dlp',
                '--cookies-from-browser', 'chrome',
                '--user-agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
                '--output', str(save_dir / '%(title)s.%(ext)s'),
                '--ignore-errors',
                '--no-overwrites',
                '--continue',
                '--playlist-start', str(start_from)
            ]
            
            if audio_only:
                cmd.extend(['--extract-audio', '--audio-format', 'm4a'])
                if self.verbose:
                    self.logger.debug("Audio-only mode enabled")
            else:
                cmd.extend(['--merge-output-format', format])
                # Use the quality parameter instead of hardcoded 'best'
                if quality == 'best':
                    cmd.extend(['--format', f'best[ext={format}]/best'])
                    if self.verbose:
                        self.logger.debug(f"Using best quality with format: {format}")
                elif quality == 'worst':
                    cmd.extend(['--format', f'worst[ext={format}]/worst'])
                    if self.verbose:
                        self.logger.debug(f"Using worst quality with format: {format}")
                else:
                    # For specific quality like 720p, 1080p, 4k, etc.
                    quality_map = {
                        '4k': '2160',
                        '1440p': '1440',
                        '1080p': '1080',
                        '720p': '720',
                        '480p': '480',
                        '360p': '360',
                        '240p': '240',
                        '144p': '144'
                    }
                    
                    height = quality_map.get(quality.lower(), quality)
                    # Use a more flexible format specification that doesn't restrict to mp4
                    # This will select the best quality with the specified height or higher
                    format_spec = f'bestvideo[height>={height}]+bestaudio/best[height>={height}]/best'
                    cmd.extend(['--format', format_spec])
                    self.logger.info(f"Using format: {format_spec}")
                    if self.verbose:
                        self.logger.debug(f"Height requirement: {height}")
            
            if limit:
                cmd.extend(['--playlist-end', str(start_from + limit - 1)])
                if self.verbose:
                    self.logger.debug(f"Playlist end: {start_from + limit - 1}")
                
            cmd.append(url)
            
            self.logger.info(f"\nStarting download...")
            if self.verbose:
                self.logger.debug(f"Full command: {' '.join(cmd)}")
            else:
                self.logger.info(f"Command: {' '.join(cmd[:5])}...")
            
            try:
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                    bufsize=1
                )
                
                stdout_lines = []
                stderr_lines = []
                
                while True:
                    stdout_line = process.stdout.readline()
                    stderr_line = process.stderr.readline()
                    
                    if stdout_line:
                        line = stdout_line.rstrip()
                        stdout_lines.append(line)
                        if self.verbose:
                            # In verbose mode, filter out excessive progress indicators
                            if '[download]' in line and '% of' in line:
                                # Only log progress every 10% or for important milestones
                                if any(keyword in line for keyword in ['100%', '50%', '25%', '75%', '10%', '20%', '30%', '40%', '60%', '70%', '80%', '90%']):
                                    self.logger.debug(line)
                                continue
                            self.logger.debug(line)
                        else:
                            # In normal mode, only show important progress lines
                            if any(keyword in line.lower() for keyword in ['download', 'error', 'warning', 'complete', 'finished']):
                                print(line)
                    
                    if stderr_line:
                        line = stderr_line.rstrip()
                        stderr_lines.append(line)
                        if self.verbose:
                            self.logger.debug(f"stderr: {line}")
                    
                    if process.poll() is not None:
                        break
                
                remaining_stdout, remaining_stderr = process.communicate()
                if remaining_stdout:
                    stdout_lines.extend(remaining_stdout.splitlines())
                if remaining_stderr:
                    stderr_lines.extend(remaining_stderr.splitlines())
                
                if process.returncode == 0:
                    self.logger.info(f"\nDownload completed successfully!")
                    self.logger.info(f"Videos saved to: {save_dir}")
                    return True
                else:
                    error_msg = f"\nDownload failed with return code: {process.returncode}"
                    if stderr_lines:
                        error_msg += f"\nLast error: {stderr_lines[-1] if stderr_lines else 'Unknown error'}"
                    self.logger.error(error_msg)
                    if self.verbose and stderr_lines:
                        for line in stderr_lines[-5:]:  # Show last 5 error lines
                            self.logger.debug(f"Error: {line}")
                    return False
                    
            except KeyboardInterrupt:
                self.logger.warning("\nDownload interrupted by user.")
                return False
            except Exception as e:
                self.logger.error(f"\nError during download: {e}")
                if self.verbose:
                    self.logger.exception("Full exception details:")
                return False
    
    def download_single_video(self, video_url: str, output_dir: str = None) -> bool:
        """
        Download a single video.
        
        Args:
            video_url: URL of the video to download
            output_dir: Directory to save the video (optional)
            
        Returns:
            True if successful, False otherwise
        """
        if not self.check_yt_dlp_installed():
            return False
            
        save_dir = Path(output_dir) if output_dir else self.output_dir
        save_dir.mkdir(exist_ok=True)
        
        if self.verbose:
            self.logger.debug(f"Single video download - URL: {video_url}")
            self.logger.debug(f"Save directory: {save_dir}")
        
        cmd = [
            'yt-dlp',
            '--cookies-from-browser', 'chrome',
            '--user-agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            '--output', str(save_dir / '%(title)s.%(ext)s'),
            '--format', 'best',
            video_url
        ]
        
        if self.verbose:
            self.logger.debug(f"Single video command: {' '.join(cmd)}")
        
        try:
            result = subprocess.run(cmd, check=True, capture_output=True, text=True)
            self.logger.info("Video downloaded successfully!")
            if self.verbose:
                self.logger.debug(f"Command output: {result.stdout}")
            return True
        except subprocess.CalledProcessError as e:
            self.logger.error(f"Error downloading video: {e}")
            if self.verbose:
                self.logger.error(f"Error output: {e.stderr}")
            return False
    
    def download_single_video_concurrent(self, video_url: str, output_dir: Path, quality: str = 'best', 
                                       format: str = 'mp4', audio_only: bool = False, video_index: int = 0, 
                                       total_videos: int = 0) -> bool:
        """
        Download a single video (for use in concurrent threads).
        
        Args:
            video_url: URL of the video to download
            output_dir: Directory to save the video
            quality: Video quality
            format: Output format
            audio_only: Download audio only
            video_index: Index of the video (for progress tracking)
            total_videos: Total number of videos (for progress tracking)
            
        Returns:
            True if successful, False otherwise
        """
        try:
            cmd = [
                'yt-dlp',
                '--cookies-from-browser', 'chrome',
                '--user-agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
                '--output', str(output_dir / '%(title)s.%(ext)s'),
                '--ignore-errors',
                '--no-overwrites',
                '--continue',
                '--no-warnings'  # Reduce noise in concurrent downloads
            ]
            
            if audio_only:
                cmd.extend(['--extract-audio', '--audio-format', 'm4a'])
            else:
                cmd.extend(['--merge-output-format', format])
                if quality == 'best':
                    cmd.extend(['--format', f'best[ext={format}]/best'])
                elif quality == 'worst':
                    cmd.extend(['--format', f'worst[ext={format}]/worst'])
                else:
                    # For specific quality like 720p, 1080p, 4k, etc.
                    quality_map = {
                        '4k': '2160', '1440p': '1440', '1080p': '1080', '720p': '720',
                        '480p': '480', '360p': '360', '240p': '240', '144p': '144'
                    }
                    height = quality_map.get(quality.lower(), quality)
                    format_spec = f'bestvideo[height>={height}]+bestaudio/best[height>={height}]/best'
                    cmd.extend(['--format', format_spec])
            
            cmd.append(video_url)
            
            # Progress message
            progress_msg = f"[{video_index}/{total_videos}]" if total_videos > 0 else ""
            self._thread_safe_log('info', f"{progress_msg} Starting download: {video_url}")
            
            if self.verbose:
                self._thread_safe_log('debug', f"Thread command: {' '.join(cmd)}")
            
            # Run the download with better error handling
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                bufsize=1
            )
            
            # Monitor progress and capture errors with timeout
            stdout_lines = []
            stderr_lines = []
            
            import time
            start_time = time.time()
            timeout = 300  # 5 minutes timeout per video
            
            while True:
                if time.time() - start_time > timeout:
                    process.terminate()
                    self._thread_safe_log('error', f"{progress_msg} Download timed out after {timeout} seconds")
                    return False
                
                stdout_line = process.stdout.readline()
                stderr_line = process.stderr.readline()
                
                if stdout_line:
                    line = stdout_line.rstrip()
                    stdout_lines.append(line)
                    if self.verbose and '[download]' in line and '% of' in line:
                        # Only log significant progress in verbose mode
                        if any(keyword in line for keyword in ['100%', '50%', '25%', '75%']):
                            self._thread_safe_log('debug', f"{progress_msg} {line}")
                
                if stderr_line:
                    line = stderr_line.rstrip()
                    stderr_lines.append(line)
                    if self.verbose:
                        self._thread_safe_log('debug', f"{progress_msg} stderr: {line}")
                
                if process.poll() is not None:
                    break
                
                # Small delay to prevent busy waiting
                time.sleep(0.1)
            
            remaining_stdout, remaining_stderr = process.communicate()
            if remaining_stdout:
                stdout_lines.extend(remaining_stdout.splitlines())
            if remaining_stderr:
                stderr_lines.extend(remaining_stderr.splitlines())
            
            if process.returncode == 0:
                self._thread_safe_log('info', f"{progress_msg} Video downloaded successfully!")
                return True
            else:
                error_msg = f"{progress_msg} Download failed with return code: {process.returncode}"
                if stderr_lines:
                    error_msg += f"\nLast error: {stderr_lines[-1] if stderr_lines else 'Unknown error'}"
                self._thread_safe_log('error', error_msg)
                if self.verbose and stderr_lines:
                    for line in stderr_lines[-3:]:  # Show last 3 error lines
                        self._thread_safe_log('debug', f"{progress_msg} Error: {line}")
                return False
                
        except Exception as e:
            self._thread_safe_log('error', f"{progress_msg} Exception downloading video: {e}")
            return False
    
    def download_videos_concurrent(self, video_urls: List[str], output_dir: Path, quality: str = 'best',
                                 format: str = 'mp4', audio_only: bool = False, max_workers: int = 4) -> bool:
        """
        Download multiple videos concurrently using ThreadPoolExecutor.
        
        Args:
            video_urls: List of video URLs to download
            output_dir: Directory to save videos
            quality: Video quality
            format: Output format
            audio_only: Download audio only
            max_workers: Maximum number of concurrent threads
            
        Returns:
            True if all downloads successful, False otherwise
        """
        if not video_urls:
            self._thread_safe_log('warning', "No videos to download")
            return False
        
        self._thread_safe_log('info', f"Starting concurrent download of {len(video_urls)} videos with {max_workers} threads")
        
        successful_downloads = 0
        failed_downloads = 0
        
        try:
            # Use ThreadPoolExecutor for concurrent downloads
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_url = {}
                for i, video_url in enumerate(video_urls, 1):
                    future = executor.submit(
                        self.download_single_video_concurrent,
                        video_url,
                        output_dir,
                        quality,
                        format,
                        audio_only,
                        i,
                        len(video_urls)
                    )
                    future_to_url[future] = video_url
                
                for future in concurrent.futures.as_completed(future_to_url):
                    video_url = future_to_url[future]
                    try:
                        success = future.result()
                        if success:
                            successful_downloads += 1
                        else:
                            failed_downloads += 1
                    except Exception as e:
                        self._thread_safe_log('error', f"Exception downloading {video_url}: {e}")
                        failed_downloads += 1
        except KeyboardInterrupt:
            self._thread_safe_log('warning', "\nDownload interrupted by user.")
            # Cancel all pending tasks
            for future in future_to_url:
                future.cancel()
            return False
        except Exception as e:
            self._thread_safe_log('error', f"Error in concurrent download: {e}")
            return False
        
        self._thread_safe_log('info', f"\nDownload Summary:")
        self._thread_safe_log('info', f"Successful: {successful_downloads}")
        self._thread_safe_log('info', f"Failed: {failed_downloads}")
        self._thread_safe_log('info', f"Videos saved to: {output_dir}")
        
        return failed_downloads == 0
    
    def _sanitize_filename(self, filename: str) -> str:
        """Sanitize filename for filesystem compatibility."""
        import re
        filename = re.sub(r'[<>:"/\\|?*]', '_', filename)
        filename = filename.strip(' .')
        # Limit length
        if len(filename) > 100:
            filename = filename[:100]
        result = filename or 'unknown_channel'
        if self.verbose:
            self.logger.debug(f"Sanitized filename: '{filename}' -> '{result}'")
        return result


def main():
    parser = argparse.ArgumentParser(
        description="Download all videos from a YouTube channel or playlist",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Download from a channel
  python youtube_channel_downloader.py https://www.youtube.com/@channelname
  python youtube_channel_downloader.py https://www.youtube.com/@channelname --quality 4k
  python youtube_channel_downloader.py https://www.youtube.com/@channelname --quality 720p
  python youtube_channel_downloader.py https://www.youtube.com/@channelname --audio-only
  python youtube_channel_downloader.py https://www.youtube.com/@channelname --limit 10
  python youtube_channel_downloader.py https://www.youtube.com/@channelname --threads 4
  python youtube_channel_downloader.py https://www.youtube.com/@channelname --threads 4 --limit 20
  
  # Download from a playlist
  python youtube_channel_downloader.py https://www.youtube.com/playlist?list=PLAYLIST_ID
  python youtube_channel_downloader.py https://www.youtube.com/playlist?list=PLAYLIST_ID --quality 1080p
  python youtube_channel_downloader.py https://www.youtube.com/playlist?list=PLAYLIST_ID --limit 5
  python youtube_channel_downloader.py https://www.youtube.com/playlist?list=PLAYLIST_ID --audio-only
  
  # Download single video
  python youtube_channel_downloader.py https://www.youtube.com/watch?v=VIDEO_ID --single
  
  # Verbose mode
  python youtube_channel_downloader.py https://www.youtube.com/@channelname --verbose
        """
    )
    
    parser.add_argument('url', help='YouTube channel URL, playlist URL, or video URL')
    parser.add_argument('--output-dir', '-o', default='downloads', 
                       help='Output directory (default: downloads)')
    parser.add_argument('--quality', '-q', default='best',
                       help='Video quality: best, worst, 4k, 1440p, 1080p, 720p, 480p, 360p, 240p, 144p (default: best)')
    parser.add_argument('--format', '-f', default='mp4',
                       help='Output format (default: mp4)')
    parser.add_argument('--audio-only', '-a', action='store_true',
                       help='Download audio only')
    parser.add_argument('--limit', '-l', type=int,
                       help='Maximum number of videos to download')
    parser.add_argument('--start-from', '-s', type=int, default=1,
                       help='Start downloading from this video number (default: 1)')
    parser.add_argument('--single', action='store_true',
                       help='Download single video instead of channel/playlist')
    parser.add_argument('--verbose', '-v', action='store_true',
                       help='Enable verbose logging with detailed output')
    parser.add_argument('--threads', '-t', type=int, default=1,
                       help='Number of concurrent download threads (default: 1, max: 10)')
    
    args = parser.parse_args()
    
    if args.threads < 1:
        parser.error("Threads must be at least 1")
    if args.threads > 16:
        parser.error("Threads cannot exceed 10 (to avoid overwhelming the server)")
    
    downloader = YouTubeChannelDownloader(args.output_dir, args.verbose)
    
    if args.verbose:
        downloader.logger.info("Verbose mode enabled - detailed logging active")
    
    if args.single:
        downloader.logger.info(f"Downloading single video: {args.url}")
        success = downloader.download_single_video(args.url, args.output_dir)
    else:
        if downloader.is_playlist_url(args.url):
            downloader.logger.info(f"Downloading videos from playlist: {args.url}")
        else:
            downloader.logger.info(f"Downloading videos from channel: {args.url}")
        success = downloader.download_videos(
            url=args.url,
            quality=args.quality,
            format=args.format,
            audio_only=args.audio_only,
            limit=args.limit,
            start_from=args.start_from,
            threads=args.threads
        )
    
    if success:
        downloader.logger.info("\nAll done!")
    else:
        downloader.logger.error("\nSomething went wrong. Check the error messages above.")
        sys.exit(1)


if __name__ == "__main__":
    main() 