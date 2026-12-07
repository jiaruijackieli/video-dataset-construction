#!/usr/bin/env python3
"""
Adobe Stock video scraper.

Searches Adobe Stock for a query and downloads the watermarked preview clips,
or (with --json-output) just writes the metadata so the clips can be pulled
later. By default it opens Chrome (Selenium) so you can log in first;
--no-login skips that.

Most of the code here is about not downloading the same clip twice. Video ids
are tracked across runs (from metadata files and filenames on disk), across
search pages within a run, and against earlier JSON outputs. That mattered a
lot once queries got into the thousands of clips.

Usage:
    # Download videos (default mode)
    python adobe_stock_scraper.py --query "nature landscape" --count 10
    python adobe_stock_scraper.py --query "ocean waves" --count 5 --no-login
    
    # Random sampling - search more videos and randomly select from them
    python adobe_stock_scraper.py --query "nature landscape" --count 10 --sample-from 50
    python adobe_stock_scraper.py --query "city skyline" --count 15 --sample-from 100 --json-output --intended-label "Urban Scenes"
    
    # Create JSON metadata instead of downloading
    python adobe_stock_scraper.py --query "nature landscape" --count 10 --json-output --intended-label "Nature Videos"
    python adobe_stock_scraper.py --query "ocean waves" --count 5 --json-output --intended-label "Water Scenes" --no-login
    
    # With filtering options:
    python adobe_stock_scraper.py --query "nature" --count 10 --max-duration 30 --exclude-titles "advertisement" "promo"
    python adobe_stock_scraper.py --query "city" --count 20 --exclude-titles "logo" "text" "watermark" --json-output --intended-label "Urban Scenes"
    python adobe_stock_scraper.py --query "animals" --count 15 --max-size 50M --max-duration 60 --exclude-titles "watermark"
    python adobe_stock_scraper.py --query "technology" --count 10 --max-size 100MB --json-output --intended-label "Tech Videos"
    
    # Random sampling with filtering:
    python adobe_stock_scraper.py --query "wildlife" --count 10 --sample-from 80 --max-duration 45 --exclude-titles "watermark" "stock"
    python adobe_stock_scraper.py --query "business" --count 20 --sample-from 150 --json-output --intended-label "Business Videos" --max-size 75M
    
    # Dynamic pagination for large queries:
    python adobe_stock_scraper.py --query "dolly in" --count 4200 --max-pages 500  # Will adapt based on filter rates

JSON Output Format:
    {
      "Intended Label": {
        "Query Used": [
          {
            "id": "stock_video_id",
            "caption": "Adobe stock caption",
            "url": "download URL or preview URL"
          }
        ]
      }
    }
"""

import requests
import json
import os
import time
import argparse
from pathlib import Path
from urllib.parse import urljoin, urlparse
import re
from typing import List, Dict, Optional, Tuple
import logging
from bs4 import BeautifulSoup
import random  # Added for random sampling

# Selenium imports for browser automation
try:
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.common.exceptions import TimeoutException, WebDriverException
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False
    print("Warning: Selenium not installed. Install with: pip install selenium")
    print("Browser authentication will not be available.")

try:
    from add_to_ignore_list import IgnoreListManager
    IGNORE_LIST_AVAILABLE = True
except ImportError:
    IGNORE_LIST_AVAILABLE = False

class AdobeStockScraper:
    def __init__(self, download_dir: str = "downloads", delay: float = 1.0, use_auth: bool = True, 
                 max_duration_seconds: int = None, min_duration_seconds: int = None, exclude_title_patterns: List[str] = None, 
                 json_output: bool = False, intended_label: str = None, max_size_bytes: int = None, sample_from: int = None,
                 ignore_list_path: str = None, query: str = None, use_ignore_list: bool = True, 
                 max_pages: int = 100, start_index: int = 1, exclude_ai_generated: bool = False, only_ai_generated: bool = False, debug_html: bool = False):
        """
        Initialize the Adobe Stock scraper.
        
        Args:
            download_dir: Directory to save downloaded videos
            delay: Delay between requests in seconds
            use_auth: Whether to use browser-based authentication (default: True)
            max_duration_seconds: Maximum video duration in seconds (None for no limit)
            min_duration_seconds: Minimum video duration in seconds (None for no limit)
            exclude_title_patterns: List of text patterns to exclude from video titles (case-insensitive)
            json_output: Whether to create JSON dictionary instead of downloading videos (default: False)
            intended_label: Label to use in JSON output structure (required if json_output is True)
            max_size_bytes: Maximum video file size in bytes (None for no limit)
            sample_from: If specified, search for this many videos and randomly sample the requested count from them (None for no sampling)
            query: Search query (used for directory organization)
            max_pages: Maximum number of search result pages to check (default: 100)
            start_index: Start at the Nth video after extraction (1-based index, default: 1)
            exclude_ai_generated: If True, exclude AI-generated videos from results (default: False)
            only_ai_generated: If True, include only AI-generated videos in results (default: False)
            debug_html: If True, save HTML content to debug files for inspection (default: False)
        """
        self.download_dir = Path(download_dir)
        self.download_dir.mkdir(exist_ok=True)
        self.delay = delay
        self.use_auth = use_auth
        self.max_duration_seconds = max_duration_seconds
        self.min_duration_seconds = min_duration_seconds
        self.exclude_title_patterns = exclude_title_patterns or []
        self.json_output = json_output
        self.intended_label = intended_label
        self.max_size_bytes = max_size_bytes
        self.sample_from = sample_from
        self.use_ignore_list = False  # Ignore list functionality disabled
        self.current_ignored_video_ids = set()  # Empty set - no ignored videos
        self.session = requests.Session()
        self.authenticated = False
        self.cookies_file = Path("adobe_stock_cookies.json")
        self.current_query = query  # Store current query for directory organization
        self.max_pages = max_pages  # Store max pages limit
        self.start_index = start_index if start_index and start_index > 0 else 1
        self.exclude_ai_generated = exclude_ai_generated
        self.only_ai_generated = only_ai_generated
        self.debug_html = debug_html
        
        if self.exclude_ai_generated and self.only_ai_generated:
            raise ValueError("Cannot specify both exclude_ai_generated and only_ai_generated - they are mutually exclusive")
        
        # Set up logging early so it can be used throughout initialization
        logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
        self.logger = logging.getLogger(__name__)
        
        # Set up debug HTML directory if debugging is enabled
        self.debug_html_dir = None
        self.debug_file_counter = 0
        if self.debug_html:
            self.debug_html_dir = Path("debug_html")
            self.debug_html_dir.mkdir(exist_ok=True)
            self.logger.info(f"Debug HTML mode enabled. Files will be saved to: {self.debug_html_dir}")
        
        # ids we've already seen this run, across all search attempts
        self.global_seen_video_ids = set()  # Track all video IDs seen across all operations
        self.existing_video_ids = set()     # Track video IDs from existing files
        
        if self.json_output and not self.intended_label:
            raise ValueError("intended_label is required when json_output is True")
        
        if self.sample_from is not None and self.sample_from <= 0:
            raise ValueError("sample_from must be a positive integer when specified")
        
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
        })
        
        # Only log filtering settings if they're actually set
        if self.max_duration_seconds:
            self.logger.debug(f"Video duration filter: max {self.max_duration_seconds} seconds")
        if self.min_duration_seconds:
            self.logger.debug(f"Video duration filter: min {self.min_duration_seconds} seconds")
        if self.max_size_bytes:
            self.logger.debug(f"Video size filter: max {self.max_size_bytes} bytes")
        if self.exclude_title_patterns:
            self.logger.debug(f"Title exclusion patterns: {self.exclude_title_patterns}")
        if self.sample_from:
            self.logger.debug(f"Random sampling: selecting from {self.sample_from} videos")
        if self.use_ignore_list:
            self.logger.debug(f"Ignore list functionality enabled")
        elif len(self.current_ignored_video_ids) > 0:
            ignore_file_info = f" from query-specific ignore list" if query else " from ignore list"
            self.logger.debug(f"Loaded {len(self.current_ignored_video_ids)} ignored video IDs{ignore_file_info}")
    
        # Try to load existing cookies if authentication is requested
        if self.use_auth:
            cookies_loaded = self.load_cookies()
            
            # If cookies couldn't be loaded, trigger browser authentication
            if not cookies_loaded:
                self.logger.info("No existing cookies found. Browser login required...")
                success = self.authenticate_with_browser()
                if not success:
                    self.logger.warning("Browser authentication failed. Continuing without authentication - may result in 401 errors for downloads.")
                    self.authenticated = False

    def _load_query_specific_ignore_list(self, query: str, ignore_list_path: str = None) -> set:
        """
        Load query-specific ignore list from a file.
        
        Args:
            query: Search query string (used to generate path if ignore_list_path not provided)
            ignore_list_path: Path to the ignore list file (None for auto-detection based on query)
            
        Returns:
            Set of video IDs to ignore
        """
        # If no query is provided, return empty set
        if not query and not ignore_list_path:
            return set()
        
        # Determine the ignore list file path
        if ignore_list_path:
            file_path = Path(ignore_list_path)
        else:
            file_path = Path(self._get_query_specific_ignore_list_path(query))
        
        # If file doesn't exist, return empty set
        if not file_path.exists():
            if query:  # Only log if we expected a file to exist
                self.logger.debug(f"No ignore list found for query '{query}' at {file_path}")
            return set()
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                
            video_ids = data.get('ignored_video_ids', [])
            if video_ids:
                ignored_ids = set(str(vid).strip() for vid in video_ids if vid and str(vid).strip())
                self.logger.info(f"Loaded {len(ignored_ids)} video IDs from query-specific ignore list: {file_path}")
                return ignored_ids
            else:
                self.logger.debug(f"Ignore list file is empty: {file_path}")
                return set()
                
        except (json.JSONDecodeError, KeyError, FileNotFoundError) as e:
            self.logger.warning(f"Could not load ignore list from {file_path}: {e}")
            return set()
        except Exception as e:
            self.logger.error(f"Error loading ignore list from {file_path}: {e}")
            return set()

    def _get_query_specific_ignore_list_path(self, query: str) -> str:
        """
        Generate a query-specific ignore list path based on the query.
        
        Args:
            query: Search query string
            
        Returns:
            Path to the query-specific ignore list file
        """
        # Clean the query using the same logic as add_to_ignore_list.py
        clean_query = re.sub(r'[^\w\s-]', '', query)  # Remove special characters except spaces and hyphens
        clean_query = re.sub(r'[-\s]+', '_', clean_query)  # Replace spaces and hyphens with underscores
        clean_query = clean_query.lower().strip('_')  # Lowercase and remove leading/trailing underscores
        
        if not clean_query:
            clean_query = 'unknown_query'
        
        ignore_list_dir = Path("ignore_list")
        ignore_list_dir.mkdir(exist_ok=True)
        
        return str(ignore_list_dir / f"{clean_query}_ignore_list.json")

    def load_existing_video_ids(self, query_dir: Path) -> set:
        """
        Load video IDs from existing files and metadata to prevent duplicates.
        
        Args:
            query_dir: Directory to check for existing videos
            
        Returns:
            Set of existing video IDs
        """
        existing_ids = set()
        
        # Method 1: Load from metadata file if it exists
        metadata_file = query_dir / "query_metadata.json"
        if metadata_file.exists():
            try:
                with open(metadata_file, 'r', encoding='utf-8') as f:
                    metadata = json.load(f)
                    video_mappings = metadata.get("video_title_mappings", {})
                    for video_id in video_mappings.keys():
                        existing_ids.add(str(video_id))
                        
                self.logger.debug(f"Loaded {len(existing_ids)} video IDs from metadata file")
            except (json.JSONDecodeError, KeyError, FileNotFoundError) as e:
                self.logger.warning(f"Could not load video IDs from metadata: {e}")
        
        # Method 2: Extract video IDs from existing filenames (now they are the video IDs)
        if query_dir.exists():
            video_extensions = ['*.mp4', '*.mov', '*.webm', '*.avi', '*.mkv']
            existing_files = []
            for ext in video_extensions:
                existing_files.extend(query_dir.glob(ext))
            
            filename_extracted_ids = set()
            for file_path in existing_files:
                filename = file_path.stem  # Get filename without extension
                
                # Since we're now using video IDs as filenames, the filename should be the video ID
                # Check if it's a valid video ID (typically 8+ digits)
                if filename.isdigit() and len(filename) >= 8:
                    filename_extracted_ids.add(filename)
            
            if filename_extracted_ids:
                self.logger.debug(f"Extracted {len(filename_extracted_ids)} video IDs from existing filenames")
                existing_ids.update(filename_extracted_ids)
        
        self.existing_video_ids.update(existing_ids)
        self.global_seen_video_ids.update(existing_ids)
        
        return existing_ids

    def is_duplicate_video(self, video_data: Dict, add_to_tracking: bool = False) -> bool:
        """
        Check if a video is a duplicate based on ID or if it's in the ignore list.
        
        Args:
            video_data: Video data dictionary
            add_to_tracking: Whether to add the video ID to global tracking if not duplicate
            
        Returns:
            True if video is a duplicate or should be ignored, False otherwise
        """
        video_id = video_data.get('id')
        if not video_id:
            return False
        
        video_id = str(video_id)
        
        # Check against all ignore lists (only if ignore list functionality is enabled)
        if self.use_ignore_list and video_id in self.current_ignored_video_ids:
            self.logger.debug(f"Video {video_id} is in ignore list - skipping (title: {video_data.get('title', 'N/A')})")
            return True
        
        if video_id in self.global_seen_video_ids:
            self.logger.debug(f"Duplicate video detected: {video_id} (title: {video_data.get('title', 'N/A')})")
            return True
        
        if add_to_tracking:
            self.global_seen_video_ids.add(video_id)
        
        return False

    def authenticate_with_browser(self) -> bool:
        """
        Open a browser for user to log in to Adobe Stock manually.
        Extract cookies after successful login.
        
        Returns:
            True if authentication successful, False otherwise
        """
        if not SELENIUM_AVAILABLE:
            self.logger.error("Selenium not available. Install with: pip install selenium")
            return False
        
        self.logger.info("Opening browser for Adobe Stock login...")
        
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
        chrome_options.add_experimental_option('useAutomationExtension', False)
        
        try:
            service = Service()  # Will use system chromedriver if available
            driver = webdriver.Chrome(service=service, options=chrome_options)
            
            # Execute script to remove webdriver property
            driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            
        except WebDriverException as e:
            self.logger.error(f"Failed to start Chrome browser: {e}")
            self.logger.info("Make sure Chrome and chromedriver are installed.")
            self.logger.info("Install chromedriver: brew install chromedriver (macOS) or download from https://chromedriver.chromium.org/")
            return False
        
        try:
            login_url = "https://stock.adobe.com/contributor"
            self.logger.info(f"Navigating to {login_url}")
            driver.get(login_url)
            
            time.sleep(3)
            
            print("\n" + "="*60)
            print("BROWSER OPENED FOR ADOBE STOCK LOGIN")
            print("="*60)
            print("1. Complete your login in the browser window")
            print("2. Navigate to any Adobe Stock page (e.g., search for videos)")
            print("3. Make sure you're fully logged in")
            print("4. Press ENTER here when you're done logging in...")
            print("="*60)
            
            input("Press ENTER after logging in: ")
            
            current_url = driver.current_url
            self.logger.info(f"Current URL: {current_url}")
            
            selenium_cookies = driver.get_cookies()
            
            if not selenium_cookies:
                self.logger.warning("No cookies found. Make sure you're logged in.")
                return False
            
            cookies_dict = {}
            for cookie in selenium_cookies:
                if cookie['domain'] in ['.adobe.com', 'stock.adobe.com', '.stock.adobe.com']:
                    cookies_dict[cookie['name']] = cookie['value']
            
            self.logger.info(f"Extracted {len(cookies_dict)} Adobe cookies")
            
            self.save_cookies(cookies_dict)
            
            self.session.cookies.update(cookies_dict)
            
            # Test authentication by accessing a protected page
            test_response = self.session.get("https://stock.adobe.com/search")
            if test_response.status_code == 200:
                self.authenticated = True
                self.logger.info("Authentication successful!")
                print("\nAuthentication successful! You can now close the browser.")
            else:
                self.logger.warning("Authentication may have failed. Will attempt scraping anyway.")
                self.authenticated = True  # Try anyway
            
            return True
            
        except Exception as e:
            self.logger.error(f"Error during browser authentication: {e}")
            return False
            
        finally:
            try:
                driver.quit()
            except:
                pass

    def load_cookies(self) -> bool:
        """
        Load saved cookies from file.
        
        Returns:
            True if cookies loaded successfully, False otherwise
        """
        if not self.cookies_file.exists():
            return False
        
        try:
            with open(self.cookies_file, 'r') as f:
                cookies = json.load(f)
            
            self.session.cookies.update(cookies)
            self.authenticated = True
            self.logger.debug(f"Loaded {len(cookies)} cookies from file")
            return True
            
        except Exception as e:
            self.logger.error(f"Error loading cookies: {e}")
            return False

    def save_cookies(self, cookies: dict) -> bool:
        """
        Save cookies to file.
        
        Args:
            cookies: Dictionary of cookies to save
            
        Returns:
            True if saved successfully, False otherwise
        """
        try:
            with open(self.cookies_file, 'w') as f:
                json.dump(cookies, f, indent=2)
            
            self.logger.debug(f"Saved {len(cookies)} cookies to {self.cookies_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"Error saving cookies: {e}")
            return False

    def is_authenticated(self) -> bool:
        """
        Check if user is authenticated by testing access to Adobe Stock.
        
        Returns:
            True if authenticated, False otherwise
        """
        try:
            response = self.session.get("https://stock.adobe.com/search", timeout=10)
            
            if response.status_code == 200:
                # Success - likely authenticated or public access
                self.authenticated = True
                return True
            else:
                # Non-200 status might indicate auth issues
                self.authenticated = False
                return False
                
        except requests.RequestException as e:
            self.logger.error(f"Error checking authentication: {e}")
            return False

    def should_filter_video(self, video_data: Dict) -> bool:
        """
        Check if a video should be filtered out based on title patterns, duration, and AI-generated status.
        
        Args:
            video_data: Video data dictionary
            
        Returns:
            True if video should be filtered out, False otherwise
        """
        title = video_data.get('title', '').lower()
        
        for pattern in self.exclude_title_patterns:
            if pattern.lower() in title:
                self.logger.debug(f"Filtering out video '{video_data.get('title', '')}' - matches exclusion pattern: '{pattern}'")
                return True
        
        is_ai_generated = video_data.get('is_ai_generated', False)
        video_title = video_data.get('title', 'Unknown')
        video_id = video_data.get('id', 'Unknown')
        
        self.logger.debug(f"AI Filtering: Video '{video_title}' (ID: {video_id}) - is_ai_generated: {is_ai_generated}, exclude_ai: {self.exclude_ai_generated}, only_ai: {self.only_ai_generated}")
        
        if self.exclude_ai_generated and is_ai_generated:
            self.logger.info(f"AI Filtering: EXCLUDED video '{video_title}' (ID: {video_id}) - AI-generated content excluded")
            return True
            
        if self.only_ai_generated and not is_ai_generated:
            self.logger.info(f"AI Filtering: EXCLUDED video '{video_title}' (ID: {video_id}) - only AI-generated content allowed")
            return True
        
        # search results don't always include duration, so this can be a no-op
        duration = video_data.get('duration_seconds')
        
        # If duration filtering is requested but no duration data is available, warn user
        if (self.max_duration_seconds or self.min_duration_seconds) and duration is None:
            # Only log this warning once per session to avoid spam
            if not hasattr(self, '_duration_warning_logged'):
                self.logger.warning("Duration filtering requested but Adobe Stock search results don't include duration information.")
                self.logger.warning("Videos may exceed your specified duration limits. Consider using a different approach to filter by duration.")
                self._duration_warning_logged = True
            return False  # Don't filter out videos without duration info
        
        if duration:
            # Maximum duration filter
            if self.max_duration_seconds and duration > self.max_duration_seconds:
                self.logger.debug(f"Filtering out video '{video_data.get('title', '')}' - duration {duration}s exceeds limit of {self.max_duration_seconds}s")
                return True
            # Minimum duration filter
            if self.min_duration_seconds and duration < self.min_duration_seconds:
                self.logger.debug(f"Filtering out video '{video_data.get('title', '')}' - duration {duration}s below minimum of {self.min_duration_seconds}s")
                return True
        
        return False

    def search_videos(self, query: str, limit: int = 10) -> List[Dict]:
        """
        Search for videos on Adobe Stock with dynamic pagination.
        
        Args:
            query: Search query string
            limit: Number of videos to find
            
        Returns:
            List of video data dictionaries
        """
        videos = []
        seen_video_ids = set()  # Track video IDs to avoid duplicates within this search
        page = 1
        
        ignore_list_size = len(self.current_ignored_video_ids) if self.use_ignore_list else 0
        
        # Dynamic pagination: Start with estimate, adapt based on filter rate
        estimated_videos_per_page = 100  # Adobe Stock typically shows ~100 videos per page
        initial_pages_needed = max(1, (limit + estimated_videos_per_page - 1) // estimated_videos_per_page)  # Ceiling division
        
        # Track filtering statistics for dynamic adjustment
        total_videos_found = 0
        total_videos_filtered = 0
        total_videos_accepted = 0
        
        # Dynamic limits with user's max_pages as hard limit
        current_max_pages = initial_pages_needed
        hard_max_pages = self.max_pages  # User-specified limit
        max_consecutive_empty = 5  # Stop after 5 empty pages
        consecutive_empty_pages = 0
        
        self.logger.info(f"Searching for candidates, estimated {initial_pages_needed} pages needed (assuming {estimated_videos_per_page} videos/page)")
        if hard_max_pages != 100:  # Only log if user changed from default
            self.logger.info(f"Hard limit: {hard_max_pages} pages maximum (user specified)")
        if ignore_list_size > 0:
            self.logger.info(f"Ignore list: {ignore_list_size} video IDs - will adapt pagination based on filter rate")
        
        self.logger.debug(f"Starting search with {len(self.global_seen_video_ids)} previously seen video IDs")
        
        while len(videos) < limit and consecutive_empty_pages < max_consecutive_empty:
            self.logger.debug(f"Page {page}: Searching for videos (have {len(videos)}/{limit})")
            
            search_urls = ["https://stock.adobe.com/search/video"]
            
            # Use relevance sorting for consistent results
            params = {
                'k': query,
                'content_type:video': '1',
                'order': 'relevance',
                'safe_search': '1',
                'search_page': page,
                'limit': '200',  # Request more results per page
            }
            
            if page <= 5 or page % 10 == 0:
                self.logger.info(f"Page {page}: Sort='relevance', Searching for candidates")
            
            page_videos = []
            for url in search_urls:
                try:
                    response = self.session.get(url, params=params, timeout=30)
                    response.raise_for_status()
                    
                    page_videos = self._extract_video_data(response.text)
                    
                    if page_videos:
                        self.logger.debug(f"Found {len(page_videos)} videos on page {page}")
                        break
                    else:
                        self.logger.debug(f"No videos found on page {page}")
                        
                except requests.RequestException as e:
                    self.logger.error(f"Error with {url}: {e}")
                    continue
            
            if not page_videos:
                consecutive_empty_pages += 1
                self.logger.debug(f"Empty page {page} (consecutive empty: {consecutive_empty_pages})")
                page += 1
                time.sleep(self.delay)
                continue
            else:
                consecutive_empty_pages = 0
                total_videos_found += len(page_videos)
                
                new_videos = []
                page_duplicates = 0
                page_ignored = 0
                page_filtered = 0
                
                for video in page_videos:
                    video_id = video.get('id')
                    
                    if not video_id or not str(video_id).strip():
                        continue
                    
                    video_id = str(video_id).strip()
                    
                    # Check against ignore list first (if enabled)
                    if self.use_ignore_list and video_id in self.current_ignored_video_ids:
                        page_ignored += 1
                        continue
                    
                    if video_id in seen_video_ids or video_id in self.global_seen_video_ids:
                        page_duplicates += 1
                        continue
                    
                    if self.should_filter_video(video):
                        page_filtered += 1
                        total_videos_filtered += 1
                        continue
                    
                    # Video passed all checks
                    seen_video_ids.add(video_id)
                    self.global_seen_video_ids.add(video_id)
                    new_videos.append(video)
                    total_videos_accepted += 1
                
                videos.extend(new_videos)
                
                self.logger.debug(f"Page {page}: +{len(new_videos)} videos (filtered: {page_filtered}, duplicates: {page_duplicates}, ignored: {page_ignored})")
                
                # Add more detailed logging to debug the issue
                if page <= 3:  # Only log first few pages to avoid spam
                    self.logger.info(f"Page {page}: Found {len(page_videos)} videos, accepted {len(new_videos)}, duplicates: {page_duplicates}, filtered: {page_filtered}, ignored: {page_ignored}")
                    if len(new_videos) == 0 and len(page_videos) > 0:
                        self.logger.warning(f"Page {page}: All {len(page_videos)} videos were filtered out! This suggests duplicate detection or filtering issues.")
                
                # Check if we're getting the same videos repeatedly (happens when Adobe Stock has limited results)
                if page > 1 and len(new_videos) == 0 and len(page_videos) > 0:
                    # If we found videos but they're all duplicates, and we have some videos already, 
                    # this likely means Adobe Stock only has a limited number of videos
                    if len(videos) > 0:
                        self.logger.info(f"Detected limited results: All {len(page_videos)} videos on page {page} are duplicates. Adobe Stock likely only has {len(videos)} total videos for this query.")
                        self.logger.info(f"Stopping search - we have {len(videos)} videos and Adobe Stock appears to have no more unique videos.")
                        break
                
                # Check if we have enough videos FIRST, before calculating acceptance rates
                if len(videos) >= limit:
                    self.logger.info(f"Found enough candidates: {len(videos)} videos collected")
                    break
                
                # Dynamic pagination adjustment based on filter rate
                if page >= initial_pages_needed and len(videos) < limit:
                    acceptance_rate = total_videos_accepted / total_videos_found if total_videos_found > 0 else 0.5
                    remaining_needed = limit - len(videos)
                    
                    # Estimate additional pages needed based on current acceptance rate
                    if acceptance_rate > 0:
                        estimated_additional_pages = max(1, int((remaining_needed / acceptance_rate) / estimated_videos_per_page) + 1)
                        desired_max_pages = page + estimated_additional_pages
                        
                        # Respect user's hard limit
                        current_max_pages = min(desired_max_pages, hard_max_pages)
                        
                        if current_max_pages < desired_max_pages:
                            self.logger.info(f"Acceptance rate: {acceptance_rate:.1%}, searching for candidates")
                            self.logger.info(f"Limited by --max-pages {hard_max_pages} (would prefer {desired_max_pages})")
                        else:
                            self.logger.info(f"Acceptance rate: {acceptance_rate:.1%}, searching for candidates")
                            self.logger.info(f"Extending search to page {current_max_pages} (was {initial_pages_needed})")
                    else:
                        # If acceptance rate is 0, add a few more pages as fallback (within hard limit)
                        current_max_pages = min(page + 5, hard_max_pages)
                        self.logger.info(f"Low acceptance rate, extending search to page {current_max_pages}")
                
                if page >= current_max_pages:
                    if current_max_pages >= hard_max_pages:
                        self.logger.info(f"Reached user limit of {hard_max_pages} pages, stopping search")
                    else:
                        self.logger.info(f"Reached page limit {current_max_pages}, stopping search")
                    break
            
            page += 1
            time.sleep(self.delay)  # Rate limiting
        
        # Final statistics
        final_acceptance_rate = total_videos_accepted / total_videos_found if total_videos_found > 0 else 0
        pages_searched = page - 1
        
        completion_msg = f"Search complete: {len(videos)} candidates found"
        completion_msg += f" | Pages: {pages_searched} | Acceptance rate: {final_acceptance_rate:.1%}"
        
        if total_videos_filtered > 0:
            completion_msg += f" | Filtered: {total_videos_filtered}"
        if ignore_list_size > 0:
            completion_msg += f" | Ignore list: {ignore_list_size} IDs"
        
        self.logger.info(completion_msg)
        
        if len(videos) < limit:
            shortage = limit - len(videos)
            if final_acceptance_rate < 0.1:  # Less than 10% acceptance
                self.logger.warning(f"Low acceptance rate ({final_acceptance_rate:.1%}) may indicate too restrictive filters")
            if ignore_list_size > shortage:
                self.logger.info(f"Large ignore list ({ignore_list_size} IDs) may be limiting results")
            
            if pages_searched >= hard_max_pages:
                estimated_pages_needed = int(limit / (final_acceptance_rate * estimated_videos_per_page)) if final_acceptance_rate > 0 else hard_max_pages * 2
                self.logger.info(f"Hit page limit of {hard_max_pages}. Try --max-pages {estimated_pages_needed} for better results")
            else:
                self.logger.info(f"Consider: broader search terms, relaxed filters, or --max-pages parameter")
        
        return videos[:limit]

    def _extract_video_data(self, html_content: str) -> List[Dict]:
        """
        Extract video data from Adobe Stock page HTML.
        
        Args:
            html_content: HTML content of the page
            
        Returns:
            List of video data dictionaries
        """
        self._save_debug_html(html_content, "search_page")
        
        videos = []
        
        # Method 1: Look for video data in embedded JavaScript
        videos_from_js = self._extract_videos_from_javascript(html_content)
        if videos_from_js:
            videos.extend(videos_from_js)
            self.logger.info(f"Extracted {len(videos_from_js)} videos from JavaScript data")
            return videos
        
        # Method 2: Look for various JSON data patterns (fallback)
        json_patterns = [
            (r'window\.__INITIAL_STATE__\s*=\s*({.*?});', 'INITIAL_STATE'),
            (r'window\.INITIAL_STATE\s*=\s*({.*?});', 'INITIAL_STATE_alt'),
            (r'__APOLLO_STATE__["\']?\s*:\s*({.*?})', 'APOLLO_STATE'),
            (r'window\.APOLLO_STATE\s*=\s*({.*?});', 'APOLLO_STATE_alt'),
            (r'"searchResults":\s*({.*?})', 'searchResults'),
            (r'"assets":\s*(\[.*?\])', 'assets'),
            (r'"videos":\s*(\[.*?\])', 'videos'),
            (r'"results":\s*(\[.*?\])', 'results'),
        ]
        
        for pattern, name in json_patterns:
            json_match = re.search(pattern, html_content, re.DOTALL)
            if json_match:
                try:
                    data = json.loads(json_match.group(1))
                    extracted = self._parse_json_data(data)
                    if extracted:
                        videos.extend(extracted)
                        self.logger.info(f"Extracted {len(extracted)} videos from JSON pattern: {name}")
                        break
                except json.JSONDecodeError as e:
                    self.logger.debug(f"Error parsing JSON with pattern {name}: {e}")
                    continue
        
        # Method 4: Use BeautifulSoup for HTML parsing (fallback)
        if not videos:
            videos = self._extract_video_data_soup(html_content)
        
        # Method 5: Regex fallback for direct video URLs (fallback)
        if not videos:
            videos = self._extract_video_data_regex(html_content)
        
        return videos

    def _extract_videos_from_javascript(self, html_content: str) -> List[Dict]:
        """
        Extract video data from embedded JavaScript in Adobe Stock pages.
        
        Args:
            html_content: HTML content of the page
            
        Returns:
            List of video data dictionaries
        """
        videos = []
        
        # Look for the specific video data structure: "video_id":{"content_id":video_id,"title":"title"...}
        # Pattern 1: More specific pattern for the video data
        pattern1 = r'"(\d{8,})":\s*\{\s*"[^"]*":\s*"[^"]*",\s*"content_id":\s*\1[^}]*?"title":\s*"([^"]+)"[^}]*?"comp_file_path":\s*"([^"]+)"[^}]*?\}'
        
        matches = re.findall(pattern1, html_content, re.DOTALL)
        
        for video_id, title, comp_path in matches:
            # the title is the most reliable place Adobe marks gen-AI clips
            is_ai_generated = self._detect_ai_generated_from_title(title)
            
            video_info = {
                'id': video_id,
                'title': title[:150],  # Limit title length
                'thumbnail_url': None,
                'preview_url': comp_path,
                'comp_url': comp_path,
                'description': '',
                'tags': [],
                'is_ai_generated': is_ai_generated
            }
            videos.append(video_info)
        
        # Pattern 2: Simpler pattern just looking for title associated with content_id
        if not videos:
            pattern2 = r'"content_id":\s*(\d{8,})[^}]*?"title":\s*"([^"]+)"[^}]*?"comp_file_path":\s*"([^"]+)"'
            
            matches = re.findall(pattern2, html_content, re.DOTALL)
            
            for video_id, title, comp_path in matches:
                is_ai_generated = self._detect_ai_generated_from_title(title)
                
                video_info = {
                    'id': video_id,
                    'title': title[:150],  # Limit title length
                    'thumbnail_url': None,
                    'preview_url': comp_path,
                    'comp_url': comp_path,
                    'description': '',
                    'tags': [],
                    'is_ai_generated': is_ai_generated
                }
                videos.append(video_info)
        
        # Pattern 3: Even simpler - just find title near content_id
        if not videos:
            pattern3 = r'"content_id":\s*(\d{8,})[^}]{1,500}?"title":\s*"([^"]+)"'
            
            matches = re.findall(pattern3, html_content, re.DOTALL)
            
            for video_id, title in matches:
                is_ai_generated = self._detect_ai_generated_from_title(title)
                
                video_info = {
                    'id': video_id,
                    'title': title[:150],  # Limit title length
                    'thumbnail_url': None,
                    'preview_url': f'https://stock.adobe.com/Download/Watermarked/{video_id}',
                    'comp_url': f'https://stock.adobe.com/Download/Watermarked/{video_id}',
                    'description': '',
                    'tags': [],
                    'is_ai_generated': is_ai_generated
                }
                videos.append(video_info)
        
        # Local duplicate check within this extraction only (don't modify global tracking here)
        unique_videos = []
        seen_ids_in_extraction = set()
        
        for video in videos:
            video_id = video.get('id')
            if video_id and video_id not in seen_ids_in_extraction:
                seen_ids_in_extraction.add(video_id)
                unique_videos.append(video)
        
        self.logger.debug(f"JavaScript extraction: Found {len(unique_videos)} unique videos from {len(videos)} total matches")
        return unique_videos

    def _extract_video_ids_and_titles_from_html(self, html_content: str) -> List[Dict]:
        """
        Extract Adobe Stock video IDs and their corresponding titles from HTML content.
        
        Args:
            html_content: HTML content of the page
            
        Returns:
            List of video data dictionaries with IDs and titles
        """
        videos = []
        
        try:
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # Look for various video container patterns in Adobe Stock
            video_selectors = [
                # Common Adobe Stock video result containers
                '[data-asset-id]',
                '.search-result',
                '.asset-item',
                '.thumbnail-container',
                '.video-thumbnail',
                '.js-glyph-video',
                '[data-id]',
                '.asset-card',
                '.media-item'
            ]
            
            seen_ids = set()
            
            for selector in video_selectors:
                elements = soup.select(selector)
                for element in elements:
                    video_data = self._extract_video_data_from_element(element)
                    if video_data and video_data['id'] not in seen_ids:
                        seen_ids.add(video_data['id'])
                        videos.append(video_data)
            
            # If we didn't find videos with the above selectors, try a more general approach
            if not videos:
                # Look for any elements with video-related data attributes
                all_elements = soup.find_all(attrs={'data-asset-id': True})
                all_elements.extend(soup.find_all(attrs={'data-id': True}))
                
                for element in all_elements:
                    video_data = self._extract_video_data_from_element(element)
                    if video_data and video_data['id'] not in seen_ids:
                        seen_ids.add(video_data['id'])
                        videos.append(video_data)
            
            self.logger.debug(f"Found {len(videos)} unique videos with titles from HTML parsing")
            
        except Exception as e:
            self.logger.error(f"Error in HTML parsing for video titles: {e}")
            video_ids = self._extract_video_ids_from_html(html_content)
            for video_id in video_ids:
                videos.append({
                    'id': video_id,
                    'title': f'Adobe_Stock_Video_{video_id}',
                    'thumbnail_url': None,
                    'preview_url': f'https://stock.adobe.com/Download/Watermarked/{video_id}',
                    'comp_url': f'https://stock.adobe.com/Download/Watermarked/{video_id}',
                    'description': '',
                    'tags': []
                })
        
        return videos
    
    def _extract_video_data_from_element(self, element) -> Optional[Dict]:
        """
        Extract video data (ID, title, etc.) from a single HTML element.
        
        Args:
            element: BeautifulSoup element
            
        Returns:
            Video data dictionary or None
        """
        video_id = None
        id_attrs = ['data-asset-id', 'data-id', 'data-video-id', 'id', 'data-content-id']
        
        for attr in id_attrs:
            potential_id = element.get(attr)
            if potential_id:
                # Clean up the ID (remove prefixes like 'asset-')
                clean_id = re.sub(r'^(asset-|video-)', '', str(potential_id))
                if clean_id.isdigit() and len(clean_id) >= 8:
                    video_id = clean_id
                    break
        
        if not video_id:
            return None
        
        title = None
        
        title_strategies = [
            # 1. Direct data attributes
            lambda el: el.get('data-title'),
            lambda el: el.get('title'),
            lambda el: el.get('alt'),
            lambda el: el.get('aria-label'),
            
            # 2. Look for title in child elements
            lambda el: self._find_title_in_children(el),
            
            # 3. Look for title in nearby elements (siblings)
            lambda el: self._find_title_in_siblings(el),
            
            # 4. Extract from various text content
            lambda el: el.get_text(strip=True) if el.get_text(strip=True) and len(el.get_text(strip=True)) > 5 else None
        ]
        
        for strategy in title_strategies:
            try:
                title = strategy(element)
                if title and len(title.strip()) > 0 and not title.isdigit():
                    # Clean up the title
                    title = title.strip()
                    # Skip if title is just the video ID or too generic
                    if title != video_id and 'adobe' not in title.lower() and len(title) > 2:
                        break
                    else:
                        title = None
            except:
                continue

        # If no good title found, use fallback
        if not title:
            title = f'Adobe_Stock_Video_{video_id}'
        
        duration_seconds = None
        duration_attrs = ['data-duration', 'data-length', 'duration', 'data-time']
        for attr in duration_attrs:
            duration_value = element.get(attr)
            if duration_value:
                try:
                    if isinstance(duration_value, str):
                        duration_str = duration_value.strip().lower()
                        if duration_str.endswith('s'):
                            duration_seconds = int(duration_str[:-1])
                            break
                        elif ':' in duration_str:
                            # Parse MM:SS format
                            parts = duration_str.split(':')
                            if len(parts) == 2:
                                minutes, seconds = parts
                                duration_seconds = int(minutes) * 60 + int(seconds)
                                break
                        elif duration_str.isdigit():
                            duration_seconds = int(duration_str)
                            break
                    elif isinstance(duration_value, (int, float)):
                        duration_seconds = int(duration_value)
                        break
                except (ValueError, TypeError):
                    continue
        
        # Construct video data
        watermarked_url = f'https://stock.adobe.com/Download/Watermarked/{video_id}'
        
        # Check for AI-generated indicators in HTML element
        self.logger.debug(f"Starting AI detection for video ID {video_id}")
        is_ai_generated = self._detect_ai_generated_from_html(element)
        self.logger.debug(f"AI detection result for video ID {video_id}: {is_ai_generated}")
        
        return {
            'id': video_id,
            'title': title[:150],  # Limit title length
            'thumbnail_url': element.get('data-thumbnail-url') or element.get('src'),
            'preview_url': watermarked_url,
            'comp_url': watermarked_url,
            'description': element.get('data-description', ''),
            'tags': [],
            'duration_seconds': duration_seconds,
            'is_ai_generated': is_ai_generated
        }
    
    def _find_title_in_children(self, element) -> Optional[str]:
        """Find title in child elements."""
        title_selectors = [
            '.title', '.name', '.caption', '.description',
            'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
            '[class*="title"]', '[class*="name"]', '[class*="caption"]',
            'figcaption', '.video-title', '.asset-title'
        ]
        
        for selector in title_selectors:
            title_elem = element.select_one(selector)
            if title_elem:
                text = title_elem.get_text(strip=True)
                if text and len(text) > 2:
                    return text
        
        return None
    
    def _find_title_in_siblings(self, element) -> Optional[str]:
        """Find title in sibling elements."""
        # Look at next few siblings for title information
        if element.parent:
            siblings = element.parent.find_all(['div', 'span', 'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'])
            for sibling in siblings[:5]:  # Check first 5 siblings
                text = sibling.get_text(strip=True)
                if text and len(text) > 5 and len(text) < 200:
                    # Skip if it looks like a video ID or generic text
                    if not text.isdigit() and 'adobe' not in text.lower():
                        return text
        
        return None

    def _extract_video_ids_from_html(self, html_content: str) -> List[str]:
        """
        Extract Adobe Stock video IDs from HTML content.
        
        Args:
            html_content: HTML content of the page
            
        Returns:
            List of video ID strings
        """
        video_ids = set()  # Use set to avoid duplicates
        
        # Pattern 1: Look for video IDs in data attributes
        patterns = [
            r'data-asset-id="(\d{8,})"',
            r'data-video-id="(\d{8,})"',
            r'data-id="(\d{8,})"',
            r'id="asset-(\d{8,})"',
            r'asset-id-(\d{8,})',
            r'/(\d{8,})/preview',
            r'/(\d{8,})/comp',
            r'asset_id["\']?\s*:\s*["\']?(\d{8,})["\']?',
            r'"id":\s*"?(\d{8,})"?',
            r'"asset_id":\s*"?(\d{8,})"?',
            r'stock\.adobe\.com/.*?/(\d{8,})',
            r'asset/(\d{8,})',
            r'video/(\d{8,})',
            r'Download/Watermarked/(\d{8,})',
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, html_content, re.IGNORECASE)
            for match in matches:
                # Ensure the ID is at least 8 digits (typical Adobe Stock format)
                if len(match) >= 8 and match.isdigit():
                    video_ids.add(match)
        
        self.logger.debug(f"Found {len(video_ids)} unique video IDs in HTML")
        return list(video_ids)

    def _parse_json_data(self, data: dict) -> List[Dict]:
        """Parse JSON data to extract video information."""
        videos = []
        
        if isinstance(data, list):
            for i, item_data in enumerate(data):
                video = self._extract_video_info(item_data, str(i))
                if video:
                    videos.append(video)
            return videos
        
        search_paths = [
            ['search', 'results'],
            ['searchResults'],
            ['data', 'search', 'results'],
            ['assets'],
            ['items'],
            ['results'],
            ['videos'],
            ['data', 'assets'],
            ['data', 'videos'],
            ['data', 'results'],
            ['response', 'results'],
            ['content', 'results'],
        ]
        
        for path in search_paths:
            current = data
            for key in path:
                if isinstance(current, dict) and key in current:
                    current = current[key]
                else:
                    current = None
                    break
            
            if current:
                if isinstance(current, dict):
                    for item_id, item_data in current.items():
                        video = self._extract_video_info(item_data, item_id)
                        if video:
                            videos.append(video)
                elif isinstance(current, list):
                    for i, item_data in enumerate(current):
                        video = self._extract_video_info(item_data, str(i))
                        if video:
                            videos.append(video)
                
                if videos:
                    break
        
        # If no videos found with standard paths, try to find any nested video data
        if not videos:
            videos = self._recursive_search_for_videos(data)
        
        return videos
    
    def _recursive_search_for_videos(self, data, max_depth=3, current_depth=0) -> List[Dict]:
        """Recursively search for video data in nested JSON structures."""
        videos = []
        
        if current_depth >= max_depth:
            return videos
        
        if isinstance(data, dict):
            video_keys = ['id', 'asset_id', 'video_id', 'title', 'name']
            has_video_data = any(key in data for key in video_keys)
            
            if has_video_data:
                asset_type = str(data.get('asset_type', '')).lower()
                content_type = str(data.get('content_type', '')).lower()
                media_type = str(data.get('media_type', '')).lower()
                
                is_video = any(vid_type in [asset_type, content_type, media_type] 
                              for vid_type in ['video', 'videos', 'motion'])
                
                # Also check for video URLs or IDs that suggest it's a video
                has_video_url = any('video' in str(data.get(key, '')).lower() 
                                  for key in ['url', 'preview_url', 'download_url'])
                
                if is_video or has_video_url or 'video' in str(data.get('title', '')).lower():
                    video = self._extract_video_info(data, str(data.get('id', data.get('asset_id', 'unknown'))))
                    if video:
                        videos.append(video)
            
            # Continue searching in nested structures
            for key, value in data.items():
                if isinstance(value, (dict, list)) and key not in ['parent', 'children']:
                    videos.extend(self._recursive_search_for_videos(value, max_depth, current_depth + 1))
        
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, (dict, list)):
                    videos.extend(self._recursive_search_for_videos(item, max_depth, current_depth + 1))
        
        return videos

    def _extract_video_info(self, item_data: dict, item_id: str) -> Optional[Dict]:
        """Extract video information from item data."""
        if not isinstance(item_data, dict):
            return None
        
        # Debug: Log when we're extracting video info
        title = item_data.get('title', item_data.get('name', 'Unknown'))
        self.logger.debug(f"EXTRACT_VIDEO_INFO: Processing '{title[:100]}' (ID: {item_id})")
        
        asset_type = item_data.get('asset_type', '').lower()
        content_type = item_data.get('content_type', '').lower()
        media_type = item_data.get('media_type', '').lower()
        
        if not any(vid_type in [asset_type, content_type, media_type] for vid_type in ['video', 'videos', 'motion']):
            return None
        
        # Extract the actual video ID from the item data
        video_id = None
        id_fields = ['id', 'asset_id', 'video_id', 'content_id']
        
        for field in id_fields:
            potential_id = item_data.get(field)
            if potential_id and (isinstance(potential_id, (str, int))):
                id_str = str(potential_id)
                # Check if it looks like an Adobe Stock video ID (8+ digits)
                if id_str.isdigit() and len(id_str) >= 8:
                    video_id = id_str
                    break
        
        # If no proper video ID found, use the item_id as fallback
        if not video_id:
            video_id = item_id
        
        duration_seconds = None
        duration_fields = ['duration', 'duration_seconds', 'length', 'length_seconds', 'time']
        for field in duration_fields:
            if field in item_data:
                try:
                    duration_value = item_data[field]
                    if isinstance(duration_value, (int, float)):
                        duration_seconds = int(duration_value)
                        break
                    elif isinstance(duration_value, str):
                        # Try to parse duration string (e.g., "30s", "1:30", "90")
                        duration_str = duration_value.strip().lower()
                        if duration_str.endswith('s'):
                            duration_seconds = int(duration_str[:-1])
                            break
                        elif ':' in duration_str:
                            # Parse MM:SS format
                            parts = duration_str.split(':')
                            if len(parts) == 2:
                                minutes, seconds = parts
                                duration_seconds = int(minutes) * 60 + int(seconds)
                                break
                        elif duration_str.isdigit():
                            duration_seconds = int(duration_str)
                            break
                except (ValueError, TypeError):
                    continue
        
        self.logger.debug(f"EXTRACT_VIDEO_INFO: About to call _detect_ai_generated for '{title[:50]}'")
        is_ai_generated = self._detect_ai_generated(item_data)
        self.logger.debug(f"EXTRACT_VIDEO_INFO: AI detection result for '{title[:50]}': {is_ai_generated}")
        
        # Construct the watermarked download URL
        watermarked_url = f'https://stock.adobe.com/Download/Watermarked/{video_id}'
        
        video_info = {
            'id': video_id,
            'title': item_data.get('title', item_data.get('name', f'Adobe_Stock_Video_{video_id}')),
            'thumbnail_url': item_data.get('thumbnail_500_url', item_data.get('thumbnail_url')),
            'preview_url': watermarked_url,
            'comp_url': watermarked_url,
            'description': item_data.get('description', ''),
            'tags': item_data.get('keywords', item_data.get('tags', [])),
            'duration_seconds': duration_seconds,
            'is_ai_generated': is_ai_generated
        }
        
        return video_info

    def _detect_ai_generated(self, item_data: dict) -> bool:
        """
        Detect if a video is AI-generated based on various indicators in the data.
        
        Args:
            item_data: Video data dictionary from Adobe Stock
            
        Returns:
            True if video appears to be AI-generated, False otherwise
        """
        if not isinstance(item_data, dict):
            self.logger.debug("AI Detection (JSON): item_data is not a dict, returning False")
            return False
        
        title = item_data.get('title', item_data.get('name', 'Unknown'))
        self.logger.debug(f"AI Detection (JSON): Checking video '{title[:100]}'")
            
        # check the title first, it's where the gen-AI tag usually shows up
        title_text = item_data.get('title', item_data.get('name', ''))
        if isinstance(title_text, str):
            ai_title_indicators = [
                'ai-generated', 'ai generated', 'artificial intelligence', 'generative ai', 
                'genai', 'gen ai', 'generated with ai', 'generated ai', 'ai generated',
                'machine generated', 'algorithmically generated'
            ]
            title_lower = title_text.lower()
            for indicator in ai_title_indicators:
                if indicator in title_lower:
                    self.logger.info(f"AI Detection (JSON): Found title indicator '{indicator}' in '{title}' - video is AI-generated")
                    return True
            
        tags = item_data.get('keywords', item_data.get('tags', []))
        if isinstance(tags, list):
            ai_indicators = ['ai-generated', 'ai generated', 'artificial intelligence', 'generative ai', 'genai']
            for tag in tags:
                if isinstance(tag, str) and any(indicator in tag.lower() for indicator in ai_indicators):
                    self.logger.info(f"AI Detection (JSON): Found tag indicator '{tag}' in '{title}' - video is AI-generated")
                    return True
        
        # Check description for AI-generated indicators  
        description = item_data.get('description', '')
        if isinstance(description, str):
            description_lower = description.lower()
            for indicator in ai_title_indicators:  # Use same indicators as title
                if indicator in description_lower:
                    self.logger.info(f"AI Detection (JSON): Found description indicator '{indicator}' in '{title}' - video is AI-generated")
                    return True
        
        # Check for specific Adobe Stock AI-generated flags
        # These field names might vary based on Adobe's API structure
        ai_flags = [
            'is_ai_generated', 'ai_generated', 'is_generated', 'generative',
            'ai_content', 'artificial', 'generated_content'
        ]
        
        for flag in ai_flags:
            flag_value = item_data.get(flag)
            if flag_value in [True, 'true', 'True', '1', 1, 'yes', 'Yes']:
                self.logger.info(f"AI Detection (JSON): Found AI flag '{flag}={flag_value}' in '{title}' - video is AI-generated")
                return True
        
        content_type = item_data.get('content_type', '')
        if isinstance(content_type, str):
            content_type_lower = content_type.lower()
            if 'ai' in content_type_lower or 'generated' in content_type_lower:
                self.logger.info(f"AI Detection (JSON): Found AI content type '{content_type}' in '{title}' - video is AI-generated")
                return True
        
        self.logger.debug(f"AI Detection (JSON): No AI indicators found in '{title}'")        
        return False

    def _detect_ai_generated_from_title(self, title: str) -> bool:
        """
        Detect if a video is AI-generated based on title text.
        
        Args:
            title: Video title string
            
        Returns:
            True if video appears to be AI-generated, False otherwise
        """
        if not isinstance(title, str):
            self.logger.debug(f"AI Detection (Title): title is not a string: {type(title)}")
            return False
        
        self.logger.debug(f"AI Detection (Title): Checking '{title[:100]}'")
        
        title_lower = title.lower()
        ai_title_indicators = [
            'ai-generated', 'ai generated', 'artificial intelligence', 'generative ai', 
            'genai', 'gen ai', 'generated with ai', 'generated ai', 'ai generated',
            'machine generated', 'algorithmically generated'
        ]
        
        for indicator in ai_title_indicators:
            if indicator in title_lower:
                self.logger.info(f"AI Detection (Title): Found indicator '{indicator}' in '{title}' - video is AI-generated")
                return True
        
        self.logger.debug(f"AI Detection (Title): No AI indicators found in '{title}'")
        return False

    def _detect_ai_generated_from_html(self, element) -> bool:
        """
        Detect if a video is AI-generated based on HTML element content and attributes.
        
        Args:
            element: BeautifulSoup element containing video information
            
        Returns:
            True if video appears to be AI-generated, False otherwise
        """
        if not element:
            self.logger.debug("AI Detection: Element is None, returning False")
            return False
        
        element_info = {
            'tag': element.name,
            'classes': element.get('class', []),
            'id': element.get('id'),
            'data_attrs': {k: v for k, v in element.attrs.items() if k.startswith('data-')}
        }
        self.logger.debug(f"AI Detection: Checking element {element_info}")
        
        # First, check for the specific Adobe Stock AI tag that was requested
        # Look for <span class="gen-ai__label" data-t="gen-ai-label">Generated with AI</span>
        ai_label_elements = element.find_all('span', class_='gen-ai__label')
        self.logger.debug(f"AI Detection: Found {len(ai_label_elements)} gen-ai__label spans in current element")
        if ai_label_elements:
            for ai_elem in ai_label_elements:
                self.logger.info(f"AI Detection: Found gen-ai__label span with text: '{ai_elem.get_text()}' - video is AI-generated")
                self._save_debug_html(str(element), f"ai_detected_element")
            return True
        
        # Also check in parent and sibling elements for the AI label
        if element.parent:
            parent_ai_labels = element.parent.find_all('span', class_='gen-ai__label')
            self.logger.debug(f"AI Detection: Found {len(parent_ai_labels)} gen-ai__label spans in parent element")
            if parent_ai_labels:
                for ai_elem in parent_ai_labels:
                    self.logger.info(f"AI Detection: Found gen-ai__label span in parent with text: '{ai_elem.get_text()}' - video is AI-generated")
                return True
            
            siblings = element.parent.find_all(['div', 'span'], recursive=False)
            self.logger.debug(f"AI Detection: Checking {len(siblings)} sibling elements for AI labels")
            for i, sibling in enumerate(siblings):
                sibling_ai_labels = sibling.find_all('span', class_='gen-ai__label')
                if sibling_ai_labels:
                    for ai_elem in sibling_ai_labels:
                        self.logger.info(f"AI Detection: Found gen-ai__label span in sibling {i} with text: '{ai_elem.get_text()}' - video is AI-generated")
                    return True
            
        # Check element text content for AI indicators
        element_text = element.get_text().lower()
        self.logger.debug(f"AI Detection: Element text content (first 200 chars): '{element_text[:200]}'")
        ai_text_indicators = [
            'ai-generated', 'ai generated', 'artificial intelligence', 'generative ai',
            'genai', 'gen ai', 'machine generated', 'algorithmically generated',
            'generated with ai'  # Added this specific text from the span
        ]
        
        for indicator in ai_text_indicators:
            if indicator in element_text:
                self.logger.info(f"AI Detection: Found text indicator '{indicator}' in element text - video is AI-generated")
                return True
        
        # Check element classes for AI-related CSS classes
        element_classes = ' '.join(element.get('class', [])).lower()
        self.logger.debug(f"AI Detection: Element classes: '{element_classes}'")
        ai_class_indicators = [
            'ai-generated', 'ai_generated', 'gen-ai', 'gen-ai__label', 'genai', 'artificial',
            'generated', 'ai-content', 'ai_content'
        ]
        
        for indicator in ai_class_indicators:
            if indicator in element_classes:
                self.logger.info(f"AI Detection: Found class indicator '{indicator}' in element classes - video is AI-generated")
                return True
        
        self.logger.debug(f"AI Detection: Element attributes: {dict(element.attrs)}")
        for attr_name, attr_value in element.attrs.items():
            attr_name_lower = attr_name.lower()
            attr_value_str = str(attr_value).lower()
            
            # Check for the specific Adobe Stock AI data attribute
            if attr_name_lower == 'data-t' and attr_value_str == 'gen-ai-label':
                self.logger.info(f"AI Detection: Found data-t='gen-ai-label' attribute - video is AI-generated")
                return True
            
            if any(ai_term in attr_name_lower for ai_term in ['ai', 'generated', 'artificial']):
                if attr_value_str in ['true', '1', 'yes']:
                    self.logger.info(f"AI Detection: Found AI attribute {attr_name}={attr_value} - video is AI-generated")
                    return True
            
            if any(ai_term in attr_value_str for ai_term in ['ai-generated', 'ai generated', 'gen-ai', 'gen-ai-label']):
                self.logger.info(f"AI Detection: Found AI indicator in attribute value {attr_name}={attr_value} - video is AI-generated")
                return True
        
        # Check for AI indicators in nearby elements (siblings, parent)
        parent = element.parent if element.parent else element
        nearby_text = parent.get_text().lower()
        self.logger.debug(f"AI Detection: Parent/nearby text (first 200 chars): '{nearby_text[:200]}'")
        
        for indicator in ai_text_indicators:
            if indicator in nearby_text:
                self.logger.info(f"AI Detection: Found text indicator '{indicator}' in nearby/parent text - video is AI-generated")
                return True
        
        self.logger.debug("AI Detection: No AI indicators found, returning False")
        return False

    def _detect_ai_generated_from_html_content(self, html_content: str, video_id: str) -> bool:
        """
        Detect if a video is AI-generated by searching for AI indicators in HTML content near the video ID.
        
        Args:
            html_content: Full HTML content of the page
            video_id: The video ID to search around
            
        Returns:
            True if video appears to be AI-generated, False otherwise
        """
        if not html_content or not video_id:
            self.logger.debug(f"AI Content Detection: Missing html_content ({bool(html_content)}) or video_id ({video_id})")
            return False
        
        self.logger.debug(f"AI Content Detection: Checking video ID {video_id} in HTML content")
            
        # Find sections of HTML that reference this video ID
        video_id_patterns = [
            rf'data-asset-id="{video_id}"',
            rf'data-video-id="{video_id}"',
            rf'asset-{video_id}',
            rf'video-{video_id}',
            rf'/video/{video_id}',
            rf'/asset/{video_id}',
            rf'Watermarked/{video_id}'
        ]
        
        # Find approximate locations where this video ID appears
        total_matches = 0
        for pattern in video_id_patterns:
            matches = list(re.finditer(pattern, html_content, re.IGNORECASE))
            total_matches += len(matches)
            self.logger.debug(f"AI Content Detection: Pattern '{pattern}' found {len(matches)} matches")
            for i, match in enumerate(matches):
                # Get surrounding context (500 characters before and after)
                start = max(0, match.start() - 500)
                end = min(len(html_content), match.end() + 500)
                context = html_content[start:end].lower()
                
                self.logger.debug(f"AI Content Detection: Match {i+1} context (first 200 chars): '{context[:200]}'")
                
                # First check for the specific Adobe Stock AI tag
                if 'gen-ai__label' in context and 'generated with ai' in context:
                    self.logger.info(f"AI Content Detection: Found gen-ai__label and 'generated with ai' text in context for video {video_id}")
                    return True
                
                ai_indicators = [
                    'ai-generated', 'ai generated', 'artificial intelligence', 'generative ai',
                    'genai', 'gen ai', 'machine generated', 'algorithmically generated',
                    'ai-content', 'ai_content', 'generated by ai', 'generated with ai'
                ]
                
                for indicator in ai_indicators:
                    if indicator in context:
                        self.logger.info(f"AI Content Detection: Found text indicator '{indicator}' in context for video {video_id}")
                        return True
                        
                # Check for AI-related CSS classes or data attributes
                ai_attribute_patterns = [
                    r'class="[^"]*gen-ai__label[^"]*"',  # Added the specific class
                    r'class="[^"]*ai[_-]?generated[^"]*"',
                    r'data-[^=]*ai[^=]*="[^"]*true[^"]*"',
                    r'data-generated="[^"]*true[^"]*"',
                    r'data-t="gen-ai-label"',  # Added the specific data attribute
                    r'class="[^"]*gen[_-]?ai[^"]*"'
                ]
                
                for attr_pattern in ai_attribute_patterns:
                    if re.search(attr_pattern, context, re.IGNORECASE):
                        self.logger.info(f"AI Content Detection: Found attribute pattern '{attr_pattern}' in context for video {video_id}")
                        return True
        
        self.logger.debug(f"AI Content Detection: No AI indicators found for video {video_id} (checked {total_matches} total matches)")
        return False

    def _save_debug_html(self, html_content: str, context: str = "page") -> None:
        """
        Save HTML content to a debug file for inspection.
        
        Args:
            html_content: HTML content to save
            context: Description of what the HTML represents (e.g., "page", "element")
        """
        if not self.debug_html or not self.debug_html_dir:
            return
            
        try:
            self.debug_file_counter += 1
            timestamp = time.strftime("%H%M%S")
            filename = f"debug_{self.debug_file_counter:03d}_{timestamp}_{context}.html"
            filepath = self.debug_html_dir / filename
            
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(html_content)
                
            self.logger.info(f"Debug HTML saved: {filepath} ({len(html_content)} characters)")
        except Exception as e:
            self.logger.error(f"Failed to save debug HTML: {e}")

    def _extract_video_data_soup(self, html_content: str) -> List[Dict]:
        """
        Use BeautifulSoup to extract video data from HTML.
        
        Args:
            html_content: HTML content of the page
            
        Returns:
            List of video data dictionaries
        """
        # Save debug HTML for BeautifulSoup parsing if debugging is enabled
        self._save_debug_html(html_content, "beautifulsoup_parsing")
        
        videos = []
        
        try:
            soup = BeautifulSoup(html_content, 'html.parser')
            
            video_selectors = [
                '[data-video-preview-url]',
                '[data-comp-url]',
                '.js-glyph-video',
                '.video-thumbnail',
                '[data-asset-type="Videos"]',
                'video',
                '.search-result[data-asset-type*="video" i]'
            ]
            
            for selector in video_selectors:
                elements = soup.select(selector)
                for i, element in enumerate(elements):
                    video_data = self._extract_element_data(element, f"soup_{selector}_{i}")
                    if video_data:
                        videos.append(video_data)
            
            if videos:
                self.logger.debug(f"BeautifulSoup found {len(videos)} videos")
            
        except Exception as e:
            self.logger.error(f"Error in BeautifulSoup parsing: {e}")
        
        return videos[:20]  # Limit results

    def _extract_element_data(self, element, element_id: str) -> Optional[Dict]:
        """Extract video data from a BeautifulSoup element."""
        attrs = element.attrs
        
        video_id = None
        id_attrs = [
            'data-asset-id', 'data-video-id', 'data-id', 'id', 
            'data-content-id', 'asset-id', 'video-id'
        ]
        
        for attr in id_attrs:
            potential_id = attrs.get(attr)
            if potential_id:
                # Clean up the ID (remove prefixes like 'asset-')
                clean_id = re.sub(r'^(asset-|video-)', '', potential_id)
                if clean_id.isdigit() and len(clean_id) >= 8:
                    video_id = clean_id
                    break
        
        # If no video ID found in attributes, try to extract from URLs or text
        if not video_id:
            for attr in ['href', 'src', 'data-src']:
                url = attrs.get(attr, '')
                if url:
                    # Extract ID from URLs like /video/123456789 or asset/123456789
                    id_match = re.search(r'/(?:video|asset)/(\d{8,})', url)
                    if id_match:
                        video_id = id_match.group(1)
                        break
        
        if not video_id:
            id_match = re.search(r'(\d{8,})', element_id)
            if id_match:
                video_id = id_match.group(1)
            else:
                video_id = element_id
        
        # Construct the watermarked download URL
        watermarked_url = f'https://stock.adobe.com/Download/Watermarked/{video_id}'
        
        title = (attrs.get('data-title') or 
                attrs.get('alt') or 
                attrs.get('title') or 
                element.get_text(strip=True) or 
                f"Adobe_Stock_Video_{video_id}")
        
        duration_seconds = None
        duration_attrs = ['data-duration', 'data-length', 'duration', 'data-time']
        for attr in duration_attrs:
            duration_value = attrs.get(attr)
            if duration_value:
                try:
                    if isinstance(duration_value, str):
                        duration_str = duration_value.strip().lower()
                        if duration_str.endswith('s'):
                            duration_seconds = int(duration_str[:-1])
                            break
                        elif ':' in duration_str:
                            # Parse MM:SS format
                            parts = duration_str.split(':')
                            if len(parts) == 2:
                                minutes, seconds = parts
                                duration_seconds = int(minutes) * 60 + int(seconds)
                                break
                        elif duration_str.isdigit():
                            duration_seconds = int(duration_str)
                            break
                    elif isinstance(duration_value, (int, float)):
                        duration_seconds = int(duration_value)
                        break
                except (ValueError, TypeError):
                    continue
        
        # Check for AI-generated indicators in HTML element
        is_ai_generated = self._detect_ai_generated_from_html(element)
        
        return {
            'id': video_id,
            'title': title[:100],  # Limit title length
            'thumbnail_url': attrs.get('data-thumbnail-url'),
            'preview_url': watermarked_url,
            'comp_url': watermarked_url,
            'description': attrs.get('data-description', ''),
            'tags': [],
            'duration_seconds': duration_seconds,
            'is_ai_generated': is_ai_generated
        }

    def _extract_video_data_regex(self, html_content: str) -> List[Dict]:
        """
        Fallback method to extract video data using regex patterns.
        
        Args:
            html_content: HTML content of the page
            
        Returns:
            List of video data dictionaries
        """
        videos = []
        video_ids = set()  # Use set to avoid duplicates
        
        # Look for video IDs in various patterns (similar to _extract_video_ids_from_html but broader)
        video_id_patterns = [
            r'data-asset-id="(\d{8,})"',
            r'data-video-id="(\d{8,})"',
            r'data-id="(\d{8,})"',
            r'id="asset-(\d{8,})"',
            r'asset-id-(\d{8,})',
            r'/video/(\d{8,})',
            r'/asset/(\d{8,})',
            r'asset_id["\']?\s*:\s*["\']?(\d{8,})["\']?',
            r'"id":\s*"?(\d{8,})"?',
            r'"asset_id":\s*"?(\d{8,})"?',
            r'stock\.adobe\.com/.*?/(\d{8,})',
            r'Download/Watermarked/(\d{8,})',
            # Additional patterns for Adobe Stock video IDs
            r'video-(\d{8,})',
            r'content-(\d{8,})',
            r'media-(\d{8,})',
        ]
        
        for i, pattern in enumerate(video_id_patterns):
            matches = re.findall(pattern, html_content, re.IGNORECASE)
            for match in matches:
                # Ensure the ID is at least 8 digits (typical Adobe Stock format)
                if len(match) >= 8 and match.isdigit():
                    video_ids.add(match)
        
        # Convert to list and create video data structures
        for j, video_id in enumerate(video_ids):
            watermarked_url = f'https://stock.adobe.com/Download/Watermarked/{video_id}'
            # Check for AI-generated indicators in HTML content around this video ID
            is_ai_generated = self._detect_ai_generated_from_html_content(html_content, video_id)
            
            video_info = {
                'id': video_id,
                'title': f'Adobe_Stock_Video_{video_id}',
                'thumbnail_url': None,
                'preview_url': watermarked_url,
                'comp_url': watermarked_url,
                'description': '',
                'tags': [],
                'duration_seconds': None,
                'is_ai_generated': is_ai_generated
            }
            videos.append(video_info)
        
        if videos:
            self.logger.debug(f"Regex extraction found {len(videos)} video IDs")
        
        return videos[:20]  # Limit fallback results

    def get_video_duration_with_ffprobe(self, video_url: str) -> Optional[int]:
        """
        Try to get video duration using ffprobe (if available).
        This is more accurate than file size estimation.
        
        Args:
            video_url: URL of the video
            
        Returns:
            Duration in seconds, or None if not available
        """
        try:
            import subprocess
            import json
            
            self.logger.info(f"Using ffprobe to get duration for video URL")
            
            cmd = [
                'ffprobe', 
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                '-show_streams',
                '-user_agent', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                video_url
            ]
            
            self.logger.debug(f"Running ffprobe command: {' '.join(cmd)}")
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            
            if result.returncode == 0:
                probe_data = json.loads(result.stdout)
                self.logger.debug(f"ffprobe succeeded, parsing JSON data")
                
                if 'format' in probe_data and 'duration' in probe_data['format']:
                    duration = float(probe_data['format']['duration'])
                    duration_int = int(duration)
                    self.logger.info(f"ffprobe found duration in format: {duration_int} seconds")
                    return duration_int
                
                # If not in format, look in video streams
                if 'streams' in probe_data:
                    for stream in probe_data['streams']:
                        if stream.get('codec_type') == 'video' and 'duration' in stream:
                            duration = float(stream['duration'])
                            duration_int = int(duration)
                            self.logger.info(f"ffprobe found duration in video stream: {duration_int} seconds")
                            return duration_int
                
                self.logger.warning("ffprobe succeeded but no duration found in output")
            else:
                self.logger.warning(f"ffprobe failed with return code {result.returncode}")
                if result.stderr:
                    self.logger.debug(f"ffprobe stderr: {result.stderr}")
                            
        except subprocess.TimeoutExpired:
            self.logger.warning("ffprobe timed out after 45 seconds")
        except (ImportError, subprocess.CalledProcessError, FileNotFoundError) as e:
            self.logger.warning(f"ffprobe not available or failed: {e}")
        except json.JSONDecodeError as e:
            self.logger.warning(f"ffprobe returned invalid JSON: {e}")
        except Exception as e:
            self.logger.warning(f"Unexpected error with ffprobe: {e}")
        
        return None

    def get_video_duration_from_partial_download(self, video_url: str, video_id: str) -> Optional[int]:
        """
        Download a small portion of the video to check its duration with ffprobe.
        This is more reliable than trying to probe the URL directly.
        
        Args:
            video_url: URL of the video
            video_id: Video ID for temporary file naming
            
        Returns:
            Duration in seconds, or None if not available
        """
        import tempfile
        import subprocess
        import json
        
        # Create a temporary file for the partial download
        temp_file = None
        try:
            headers = {'Range': 'bytes=0-2097151'}  # First 2MB
            response = self.session.get(video_url, headers=headers, timeout=30, stream=True)
            
            if response.status_code in [200, 206]:  # Success or partial content
                with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as temp_file:
                    temp_filename = temp_file.name
                    
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            temp_file.write(chunk)
                
                self.logger.info(f"Downloaded partial video ({len(response.content) if hasattr(response, 'content') else 'unknown'} bytes) for duration check")
                
                cmd = [
                    'ffprobe', 
                    '-v', 'quiet',
                    '-print_format', 'json',
                    '-show_format',
                    temp_filename
                ]
                
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
                
                if result.returncode == 0:
                    probe_data = json.loads(result.stdout)
                    
                    if 'format' in probe_data and 'duration' in probe_data['format']:
                        duration = float(probe_data['format']['duration'])
                        duration_int = int(duration)
                        self.logger.info(f"ffprobe found duration from partial download: {duration_int} seconds")
                        return duration_int
                else:
                    self.logger.debug(f"ffprobe failed on partial download: {result.stderr}")
                    
        except Exception as e:
            self.logger.debug(f"Could not get duration from partial download: {e}")
        finally:
            # Clean up temporary file
            if temp_file and hasattr(temp_file, 'name'):
                try:
                    import os
                    os.unlink(temp_filename)
                except:
                    pass
        
        return None

    def get_video_duration_from_url(self, video_url: str, video_id: str = None) -> Optional[int]:
        """
        Try to get video duration from URL metadata without downloading the full video.
        
        Args:
            video_url: URL of the video
            video_id: Video ID for temporary file naming
            
        Returns:
            Duration in seconds, or None if not available
        """
        # First try ffprobe directly on URL (usually won't work for Adobe Stock)
        duration = self.get_video_duration_with_ffprobe(video_url)
        if duration:
            return duration
        
        # If that fails, try partial download + ffprobe (more reliable)
        if video_id:
            duration = self.get_video_duration_from_partial_download(video_url, video_id)
            if duration:
                return duration
        
        # Fallback to file size estimation (improved version)
        try:
            headers = {'Range': 'bytes=0-8192'}  # Get first 8KB to read metadata
            response = self.session.get(video_url, headers=headers, timeout=10, stream=True)
            
            if response.status_code in [200, 206]:  # Success or partial content
                content_length = response.headers.get('content-length')
                if content_length:
                    file_size_mb = int(content_length) / (1024 * 1024)
                    estimated_duration = int(file_size_mb / 0.8)  # ~0.8MB per second for HD video
                    
                    self.logger.info(f"File size: {file_size_mb:.1f}MB, estimated duration: {estimated_duration}s")
                    
                    if 1 <= estimated_duration <= 600:
                        self.logger.info(f"Using file size estimation: {estimated_duration}s (based on {file_size_mb:.1f}MB at ~0.8MB/sec)")
                        return estimated_duration
                    else:
                        self.logger.warning(f"File size estimation seems unrealistic: {estimated_duration}s from {file_size_mb:.1f}MB - skipping estimation")
                    
        except Exception as e:
            self.logger.debug(f"Could not get duration from URL metadata: {e}")
        
        return None

    def download_video(self, video_data: Dict, filename: Optional[str] = None, query_prefix: Optional[str] = None, index: Optional[int] = None) -> Tuple[bool, Optional[str]]:
        """
        Download a video thumbnail.
        
        Args:
            video_data: Video data dictionary
            filename: Optional custom filename
            query_prefix: Optional query-based prefix for filename
            index: Optional index for sequential naming
            
        Returns:
            Tuple of (success: bool, filename: str) where filename is the actual filename used
        """
        # Get the video ID and construct the watermarked download URL
        video_id = video_data.get('id')
        if not video_id:
            self.logger.warning("No video ID found in video data")
            return False, None
        
        video_id = str(video_id).strip()
        
        # skip if we already have this video id on disk, even under a different filename
        if video_id in self.existing_video_ids:
            print(f"Skipping {video_id} (already exists)")
            return False, None
        
        # Check if we've processed this video ID in current session
        if video_id in self.global_seen_video_ids and video_id not in self.existing_video_ids:
            # This means we've seen it in current session but it's not in existing files
            # This could happen if it was filtered out earlier, so we can try again
            self.logger.debug(f"Video {video_id} seen in current session but not in existing files, proceeding...")
        
        # Use watermarked download URL - prioritize comp_url if it exists, otherwise construct it
        download_url = video_data.get('comp_url') or video_data.get('preview_url')
        
        # If no URL is provided or it doesn't match the watermarked pattern, construct it
        if not download_url or 'Download/Watermarked/' not in download_url:
            download_url = f'https://stock.adobe.com/Download/Watermarked/{video_id}'
            self.logger.debug(f"Constructed watermarked download URL: {download_url}")
        
        duration_filtering_enabled = bool(self.max_duration_seconds or self.min_duration_seconds)
        current_duration = video_data.get('duration_seconds')
        
        self.logger.debug(f"Video {video_id}: current_duration = {current_duration}, max_duration_seconds = {self.max_duration_seconds}, min_duration_seconds = {self.min_duration_seconds}")
        
        # If we already have duration info from search results, check it now
        if current_duration is not None and duration_filtering_enabled:
            if self.max_duration_seconds and current_duration > self.max_duration_seconds:
                print(f"Skipping {video_id} (duration {current_duration}s > {self.max_duration_seconds}s)")
                return False, None
            if self.min_duration_seconds and current_duration < self.min_duration_seconds:
                print(f"Skipping {video_id} (duration {current_duration}s < {self.min_duration_seconds}s)")
                return False, None
            self.logger.debug(f"Video {video_id} duration {current_duration}s - within acceptable range")
        
        if not filename:
            extension = '.mp4'  # Adobe Stock videos are typically mp4
            filename = f"{video_id}{extension}"
        
        filepath = self.download_dir / filename
        
        # Check if file with this video ID already exists
        if filepath.exists():
            self.logger.debug(f"File {filename} already exists, skipping...")
            # Add to existing video IDs if not already there
            self.existing_video_ids.add(video_id)
            return True, filename

        video_title = video_data.get('title', f'Video_{video_id}')
        if len(video_title) > 80:
            video_title = video_title[:77] + "..."
        print(f"Downloading: {video_title}")

        try:
            # Check file size before downloading if max_size_bytes is set
            if self.max_size_bytes:
                try:
                    # Send HEAD request to get Content-Length without downloading
                    head_response = self.session.head(download_url, timeout=10)
                    content_length = head_response.headers.get('content-length')
                    
                    if content_length:
                        file_size_bytes = int(content_length)
                        if file_size_bytes > self.max_size_bytes:
                            size_mb = file_size_bytes / (1024 * 1024)
                            max_size_mb = self.max_size_bytes / (1024 * 1024)
                            print(f"Skipping {video_id} (size {size_mb:.1f}MB > {max_size_mb:.1f}MB)")
                            return False, None
                        else:
                            size_mb = file_size_bytes / (1024 * 1024)
                            max_size_mb = self.max_size_bytes / (1024 * 1024)
                            self.logger.debug(f"Video {video_id} file size {size_mb:.1f}MB - within limit of {max_size_mb:.1f}MB")

                except Exception as e:
                    self.logger.debug(f"Error checking file size for {video_id}: {e} - proceeding with download")
            
            # Use the session with proper headers for Adobe Stock
            response = self.session.get(download_url, stream=True, timeout=60)
            response.raise_for_status()
            
            content_type = response.headers.get('content-type', '').lower()
            if 'video' not in content_type and 'application/octet-stream' not in content_type:
                self.logger.debug(f"Unexpected content type for {filename}: {content_type}")
                # Continue anyway as Adobe Stock might return different content types
            
            # Double-check file size during download if we couldn't check it beforehand
            if self.max_size_bytes:
                content_length = response.headers.get('content-length')
                if content_length:
                    file_size_bytes = int(content_length)
                    if file_size_bytes > self.max_size_bytes:
                        size_mb = file_size_bytes / (1024 * 1024)
                        max_size_mb = self.max_size_bytes / (1024 * 1024)
                        print(f"Skipping {video_id} (size {size_mb:.1f}MB > {max_size_mb:.1f}MB)")
                        return False, None
            
            downloaded_bytes = 0
            with open(filepath, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        downloaded_bytes += len(chunk)
                        
                        # Check downloaded size if max_size_bytes is set
                        if self.max_size_bytes and downloaded_bytes > self.max_size_bytes:
                            size_mb = downloaded_bytes / (1024 * 1024)
                            max_size_mb = self.max_size_bytes / (1024 * 1024)
                            print(f"Skipping {video_id} (size {size_mb:.1f}MB > {max_size_mb:.1f}MB)")
                            filepath.unlink()
                            return False, None
            
            # Check if the downloaded file has a reasonable size
            file_size = filepath.stat().st_size
            if file_size < 1024:  # Less than 1KB might indicate an error
                self.logger.warning(f"Downloaded file {filename} is very small ({file_size} bytes) - might be an error page")
                # Don't delete automatically, let the user decide
            
            self.existing_video_ids.add(video_id)
            
            # Now check duration if filtering is enabled and we don't have duration info yet
            if duration_filtering_enabled and current_duration is None:
                self.logger.debug(f"Checking duration of downloaded video {video_id} with ffprobe...")
                actual_duration = self.get_video_duration_from_file(filepath)
                
                if actual_duration:
                    self.logger.debug(f"ffprobe found duration: {actual_duration} seconds")
                    
                    duration_ok = True
                    if self.max_duration_seconds and actual_duration > self.max_duration_seconds:
                        print(f"Removed {video_id} (duration {actual_duration}s > {self.max_duration_seconds}s)")
                        duration_ok = False
                    if self.min_duration_seconds and actual_duration < self.min_duration_seconds:
                        print(f"Removed {video_id} (duration {actual_duration}s < {self.min_duration_seconds}s)")
                        duration_ok = False
                    
                    if not duration_ok:
                        filepath.unlink()
                        # Remove from existing video IDs since we deleted it
                        self.existing_video_ids.discard(video_id)
                        return False, None
                    else:
                        self.logger.debug(f"Video {video_id} duration {actual_duration}s - within acceptable range")
                        video_data['duration_seconds'] = actual_duration
                else:
                    self.logger.debug(f"Could not determine duration for {filename} - keeping file anyway")
            
            file_size_mb = file_size / (1024 * 1024)
            print(f"Downloaded: {filename} ({file_size_mb:.1f}MB)")
            
            return True, filename
            
        except requests.RequestException as e:
            print(f"Error downloading {video_id}: {e}")
            if filepath.exists():
                filepath.unlink()  # Remove partial file
            return False, None

    def get_video_duration_from_file(self, filepath) -> Optional[int]:
        """
        Get video duration from a downloaded file using ffprobe.
        
        Args:
            filepath: Path to the video file
            
        Returns:
            Duration in seconds, or None if not available
        """
        try:
            import subprocess
            import json
            
            cmd = [
                'ffprobe', 
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                str(filepath)
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            
            if result.returncode == 0:
                probe_data = json.loads(result.stdout)
                
                if 'format' in probe_data and 'duration' in probe_data['format']:
                    duration = float(probe_data['format']['duration'])
                    return int(duration)
                    
        except Exception as e:
            self.logger.debug(f"Could not get duration from file {filepath}: {e}")
        
        return None

    def scrape_and_download(self, query: str, count: int = 10) -> int:
        """
        Scrape and download videos for a given query.
        
        Args:
            query: Search query string
            count: Number of videos to download
            
        Returns:
            Number of videos downloaded
        """
        if self.json_output:
            search_count = self.sample_from if self.sample_from and self.sample_from > count else count
            return self._handle_json_output_mode(query, count, search_count)
        
        original_download_dir = self.download_dir
        
        clean_query = re.sub(r'[^\w\s-]', '', query)
        clean_query = re.sub(r'[-\s]+', '_', clean_query)
        clean_query = clean_query.lower().strip('_')
        
        query_dir = self.download_dir / clean_query
        query_dir.mkdir(exist_ok=True)
        
        # Update download directory to the query subdirectory
        self.download_dir = query_dir
        
        metadata = {
            "query": query,
            "requested_count": count,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
            "total_videos_downloaded": 0,
            "search_parameters": {
                "max_duration_seconds": self.max_duration_seconds,
                "min_duration_seconds": self.min_duration_seconds,
                "max_size_bytes": self.max_size_bytes,
                "exclude_title_patterns": self.exclude_title_patterns,
                "sample_from": self.sample_from,
                "intended_label": self.intended_label,
                "exclude_ai_generated": self.exclude_ai_generated,
                "only_ai_generated": self.only_ai_generated
            }
        }
        
        metadata_file = query_dir / "query_metadata.json"
        
        # Load existing video IDs to prevent duplicates
        existing_video_ids = self.load_existing_video_ids(query_dir)
        
        # Count existing video files (exclude metadata files)
        video_extensions = ['.mp4', '.mov', '.webm', '.avi', '.mkv']
        
        existing_files = list(query_dir.glob("*.mp4")) + \
                        list(query_dir.glob("*.mov")) + \
                        list(query_dir.glob("*.webm")) + \
                        list(query_dir.glob("*.avi")) + \
                        list(query_dir.glob("*.mkv"))
        
        existing_files = [f for f in existing_files if f.name != "query_metadata.json"]
        existing_count = len(existing_files)
        
        if existing_count > 0:
            print(f"Found {existing_count} existing videos")
        
        # Load existing metadata to preserve video file mappings
        existing_video_mappings = {}
        if metadata_file.exists():
            try:
                with open(metadata_file, 'r', encoding='utf-8') as f:
                    existing_metadata = json.load(f)
                    existing_video_mappings = existing_metadata.get("video_title_mappings", {})
                    metadata["created_at"] = existing_metadata.get("created_at", metadata["created_at"])
            except (json.JSONDecodeError, KeyError):
                # If existing file is corrupted, start fresh
                pass
        
        needed_count = count - existing_count if count > existing_count else 0
        
        if needed_count <= 0:
            print(f"Already have {existing_count} videos, no additional downloads needed")
            
            # Still update metadata file
            with open(query_dir / "query_metadata.js", 'w', encoding='utf-8') as f:
                f.write(f'const {clean_query}_metadata = ')
                json.dump(metadata, f, indent=2, ensure_ascii=False)
                f.write(';')
            
            with open(metadata_file, 'w', encoding='utf-8') as f:
                json.dump(metadata, f, indent=2, ensure_ascii=False)
            
            return existing_count
        
        print(f"Need to download {needed_count} more videos")
        print(f"Downloads will be saved to: {query_dir}")
        
        print(f"Target: {count} total videos | Currently have: {existing_count} | Need: {needed_count}")
        print("Progress will be shown every 5 downloads and after each search attempt")

        try:
            # Check if we need to implement sampling logic
            if self.sample_from and self.sample_from > needed_count:
                print(f"Sampling mode: Collecting {self.sample_from} video IDs, then randomly selecting {needed_count} for download")
                
                # Phase 1: Collect sample_from amount of candidate videos
                all_candidate_videos = []
                total_filtered_count = 0
                search_attempts = 0
                max_search_attempts = 10
                
                # Search iteratively until we have enough candidates
                while len(all_candidate_videos) < self.sample_from and search_attempts < max_search_attempts:
                    search_attempts += 1
                    
                    remaining_needed = self.sample_from - len(all_candidate_videos)
                    current_search_limit = max(remaining_needed * 2, 50)  # Search for 2x what we need
                    
                    search_msg = f"Sampling search attempt {search_attempts}: Need {remaining_needed} more candidates, searching for {current_search_limit} videos"
                    self.logger.debug(search_msg)
                    
                    videos = self.search_videos(query, current_search_limit)
                    
                    if not videos:
                        self.logger.warning("No videos found for the given query")
                        break
                    
                    existing_candidate_ids = {v.get('id') for v in all_candidate_videos}
                    new_videos = []
                    for video in videos:
                        video_id = video.get('id')
                        if (video_id and 
                            video_id not in existing_video_ids and 
                            video_id not in existing_candidate_ids):
                            new_videos.append(video)
                    
                    attempt_filtered_count = 0
                    for video in new_videos:
                        if self.should_filter_video(video):
                            attempt_filtered_count += 1
                            total_filtered_count += 1
                            continue
                        
                        all_candidate_videos.append(video)
                        
                        if len(all_candidate_videos) >= self.sample_from:
                            break
                    
                    if attempt_filtered_count > 0:
                        self.logger.debug(f"Filtered out {attempt_filtered_count} videos in sampling attempt {search_attempts}")
                    
                    self.logger.debug(f"Now have {len(all_candidate_videos)} candidate videos (target: {self.sample_from})")
                    
                    # Break if no new videos were found
                    if not new_videos:
                        self.logger.debug(f"No new videos found in sampling attempt {search_attempts}")
                        break
                
                # Phase 2: Randomly sample from candidates
                if len(all_candidate_videos) >= needed_count:
                    if len(all_candidate_videos) >= self.sample_from:
                        # We have enough candidates for proper sampling
                        videos_to_download = random.sample(all_candidate_videos, needed_count)
                        print(f"Randomly selected {needed_count} videos from {len(all_candidate_videos)} candidates")
                    else:
                        # We have fewer candidates than requested, but still enough for our target
                        videos_to_download = random.sample(all_candidate_videos, needed_count)
                        print(f"Randomly selected {needed_count} videos from {len(all_candidate_videos)} available candidates (fewer than {self.sample_from} found)")
                else:
                    # We don't have enough candidates
                    videos_to_download = all_candidate_videos
                    print(f"Warning: Could only find {len(videos_to_download)} videos that pass filters, downloading all of them")
                videos_to_download = videos_to_download[self.start_index-1:]
                
                # Phase 3: Download the selected videos
                successful_downloads = 0
                video_title_mapping = {}
                total_videos_processed = len(videos_to_download)
                
                print(f"Starting downloads for {len(videos_to_download)} selected videos...")
                
                for i, video in enumerate(videos_to_download):
                    success, filename = self.download_video(video, index=i + 1)
                    if success:
                        successful_downloads += 1
                        # Store the mapping between video ID and title
                        video_title_mapping[video['id']] = video['title']
                    
                    # Rate limiting between downloads
                    time.sleep(self.delay)

            else:
                # MODIFIED LOGIC: Continue searching until target is reached
                successful_downloads = 0
                video_title_mapping = {}
                total_videos_processed = 0
                total_filtered_count = 0
                search_attempts = 0
                
                # Base search parameters
                base_max_attempts = 20
                base_videos_per_attempt_multiplier = 3
                
                max_search_attempts = base_max_attempts
                videos_per_attempt_multiplier = base_videos_per_attempt_multiplier
                
                videos_per_attempt = int(needed_count * videos_per_attempt_multiplier)  # Start with calculated multiplier for better odds
                all_processed_video_ids = set()  # Track all video IDs we've already processed
                
                self.logger.debug(f"Starting search process with {len(self.global_seen_video_ids)} video IDs already tracked (including {len(existing_video_ids)} existing)")
                
                # Continue searching and downloading until we reach the target
                while successful_downloads < needed_count and search_attempts < max_search_attempts:
                    search_attempts += 1
                    
                    remaining_needed = needed_count - successful_downloads
                    current_search_limit = max(remaining_needed * int(videos_per_attempt_multiplier * 2), videos_per_attempt)  # Search for more than we need
                    
                    search_msg = f"Search attempt {search_attempts}: Need {remaining_needed} more videos, searching for {current_search_limit} candidates"
                    self.logger.debug(search_msg)
                    
                    if search_attempts == 1 or search_attempts % 3 == 0:
                        print(f"Search attempt {search_attempts}: {successful_downloads}/{needed_count} downloaded, looking for more candidates...")
                    
                    videos = self.search_videos(query, current_search_limit)
                    
                    if not videos:
                        self.logger.warning("No videos found for the given query")
                        break
                    
                    # Filter out videos we've already processed and existing videos
                    new_videos = []
                    for video in videos:
                        video_id = video.get('id')
                        if (video_id and 
                            video_id not in self.existing_video_ids and 
                            video_id not in all_processed_video_ids):
                            new_videos.append(video)
                            all_processed_video_ids.add(video_id)  # Mark as processed
                    
                    if not new_videos:
                        self.logger.debug(f"No new videos found in search attempt {search_attempts} - all were duplicates")
                        videos_per_attempt = int(videos_per_attempt * 1.5)
                        continue
                    
                    candidate_videos = []
                    attempt_filtered_count = 0
                    for video in new_videos:
                        if self.should_filter_video(video):
                            attempt_filtered_count += 1
                            total_filtered_count += 1
                            continue
                        candidate_videos.append(video)
                    
                    if attempt_filtered_count > 0:
                        self.logger.debug(f"Filtered out {attempt_filtered_count} videos based on title patterns in search attempt {search_attempts}")
                    
                    if not candidate_videos:
                        self.logger.debug(f"No valid candidates after filtering in search attempt {search_attempts}")
                        continue
                    
                    if search_attempts == 1:
                        print(f"Found {len(candidate_videos)} videos to process...")
                    
                    # Apply start_index slicing here so --start works in non-sampling mode
                    candidate_videos = candidate_videos[self.start_index-1:]
                    
                    attempt_downloads = 0
                    for i, video in enumerate(candidate_videos):
                        if successful_downloads >= needed_count:
                            break
                        
                        total_videos_processed += 1
                        
                        success, filename = self.download_video(video)
                        if success:
                            successful_downloads += 1
                            attempt_downloads += 1
                            # Store the mapping between video ID and title
                            video_title_mapping[video['id']] = video['title']
                            
                            # Log actual download progress every few downloads
                            if successful_downloads % 5 == 0 or successful_downloads >= needed_count:
                                remaining = needed_count - successful_downloads
                                if remaining > 0:
                                    print(f"Progress: {successful_downloads}/{needed_count} downloaded ({remaining} remaining)")
                                else:
                                    print(f"Target reached: {successful_downloads}/{needed_count} downloaded")
                        
                        # Rate limiting between downloads
                        time.sleep(self.delay)
                    
                    if search_attempts > 1 and attempt_downloads > 0:
                        print(f"Search attempt {search_attempts}: Downloaded {attempt_downloads} videos")
                    elif search_attempts > 1 and attempt_downloads == 0:
                        self.logger.debug(f"Search attempt {search_attempts}: No successful downloads from {len(candidate_videos)} candidates")
                    
                    # If we got no successful downloads from this batch, increase the search multiplier
                    if attempt_downloads == 0:
                        videos_per_attempt = int(videos_per_attempt * 2)
                        self.logger.debug(f"No successful downloads in this attempt, increasing search multiplier to {videos_per_attempt}")
                    
                    # If we still need more videos, continue searching
                    if successful_downloads < needed_count:
                        remaining = needed_count - successful_downloads
                        if search_attempts < max_search_attempts:
                            self.logger.debug(f"Still need {remaining} more videos, continuing search...")
                            time.sleep(self.delay)  # Rate limiting between search attempts
            
            total_files = existing_count + successful_downloads
            print(f"Download complete: {successful_downloads} new videos downloaded, {total_files} total")
            
            if successful_downloads < needed_count:
                remaining = needed_count - successful_downloads
                warning_msg = f"Warning: Could not download all requested videos. Missing {remaining} videos."
                print(warning_msg)
                if self.max_size_bytes is not None:
                    print(f"Consider increasing max_size_bytes (currently {self.max_size_bytes / (1024*1024):.1f}MB)")
                if self.max_duration_seconds or self.min_duration_seconds:
                    print(f"Consider adjusting duration filters (currently {self.min_duration_seconds}-{self.max_duration_seconds}s)")
            
            # Update metadata with download completion info and video mappings
            try:
                metadata["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
                metadata["total_videos_downloaded"] = total_files
                metadata["last_download_session"] = {
                    "requested_count": count,
                    "new_downloads": successful_downloads,
                    "videos_processed": total_videos_processed,
                    "videos_filtered_out": total_filtered_count,
                    "search_attempts": search_attempts,
                    "existing_videos_at_start": len(existing_video_ids),
                    "max_search_attempts_reached": search_attempts >= max_search_attempts,
                    "session_timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
                }
                
                # Add sampling information if sampling was used
                if self.sample_from and self.sample_from > needed_count:
                    metadata["last_download_session"]["sampling_info"] = {
                        "sample_from": self.sample_from,
                        "candidates_found": len(all_candidate_videos) if 'all_candidate_videos' in locals() else 0,
                        "videos_selected": len(videos_to_download) if 'videos_to_download' in locals() else 0,
                        "sampling_mode": True
                    }
                
                if "video_title_mappings" not in metadata:
                    metadata["video_title_mappings"] = {}
                
                metadata["video_title_mappings"] = existing_video_mappings.copy()
                metadata["video_title_mappings"].update(video_title_mapping)
                
                with open(metadata_file, 'w', encoding='utf-8') as f:
                    json.dump(metadata, f, indent=2, ensure_ascii=False)
                
                self.logger.debug(f"Updated metadata with {len(video_title_mapping)} new video file mappings")
            except Exception as e:
                self.logger.warning(f"Failed to update metadata file: {e}")
            
            return total_files
            
        finally:
            self.download_dir = original_download_dir

    def _handle_json_output_mode(self, query: str, count: int, search_count: int) -> int:
        """
        Handle JSON output mode - search for videos and create JSON instead of downloading.
        
        Args:
            query: Search query string
            count: Number of videos to include in JSON
            search_count: Number of videos to search for (may be different from count due to sampling)
            
        Returns:
            Number of videos processed for JSON output
        """
        self.logger.debug(f"JSON output mode: searching for {search_count} videos to get {count} for JSON output")
        
        try:
            # same duplicate checks as download mode, but against older JSON outputs
            # Create a temporary directory to check for existing JSON output duplicates
            clean_query = re.sub(r'[^\w\s-]', '', query)
            clean_query = re.sub(r'[-\s]+', '_', clean_query)
            clean_query = clean_query.lower().strip('_')
            
            # Check for existing JSON files that might contain duplicates
            existing_json_files = list(self.download_dir.glob(f"{clean_query}*.json"))
            existing_video_ids_in_json = set()
            
            if existing_json_files:
                self.logger.debug(f"Found {len(existing_json_files)} existing JSON files, checking for duplicate video IDs...")
                for json_file in existing_json_files:
                    try:
                        with open(json_file, 'r', encoding='utf-8') as f:
                            json_data = json.load(f)
                            # Extract video IDs from existing JSON structure
                            for label_data in json_data.values():
                                if isinstance(label_data, dict):
                                    for query_data in label_data.values():
                                        if isinstance(query_data, list):
                                            for video_entry in query_data:
                                                if isinstance(video_entry, dict) and 'id' in video_entry:
                                                    existing_video_ids_in_json.add(str(video_entry['id']))
                    except (json.JSONDecodeError, KeyError, TypeError) as e:
                        self.logger.warning(f"Could not parse existing JSON file {json_file}: {e}")
                
                if existing_video_ids_in_json:
                    self.logger.debug(f"Found {len(existing_video_ids_in_json)} video IDs in existing JSON files")
                    # Add these to global tracking to avoid duplicates
                    self.global_seen_video_ids.update(existing_video_ids_in_json)
            
            # Calculate ignore list impact and adjust search parameters accordingly
            ignore_list_size = len(self.current_ignored_video_ids) if self.use_ignore_list else 0
            total_excluded_count = ignore_list_size + len(existing_video_ids_in_json)
            
            # keep searching until enough videos survive the filters
            all_candidate_videos = []
            total_filtered_count = 0
            search_attempts = 0
            
            # Adjust search parameters based on ignore list and existing JSON size
            base_max_attempts = 5
            base_multiplier = 2
            
            if total_excluded_count > 0:
                # For large exclude lists (ignore + existing JSON), be more aggressive
                exclude_ratio_estimate = min(total_excluded_count / 1000, 0.6)  # Cap at 60% estimated exclude ratio
                search_multiplier = max(1.5, 1 + (exclude_ratio_estimate * 2))
                
                max_search_attempts = int(base_max_attempts * search_multiplier)
                videos_per_attempt_multiplier = max(base_multiplier, base_multiplier * search_multiplier)
                
                if ignore_list_size > 0:
                    print(f"Ignore list contains {ignore_list_size} video IDs")
                if existing_video_ids_in_json:
                    print(f"Found {len(existing_video_ids_in_json)} video IDs in existing JSON files")
                print(f"Expanding JSON search: max_attempts={max_search_attempts}, search_multiplier={videos_per_attempt_multiplier:.1f}x")
            else:
                max_search_attempts = base_max_attempts
                videos_per_attempt_multiplier = base_multiplier
            
            videos_per_attempt = search_count * videos_per_attempt_multiplier  # Start with calculated multiplier
            
            print(f"Searching for {count} videos for JSON output...")
            
            # Phase 1: Collect candidate videos
            while len(all_candidate_videos) < search_count and search_attempts < max_search_attempts:
                search_attempts += 1
                current_search_limit = int(videos_per_attempt_multiplier * search_attempts * search_count)
                
                search_msg = f"Search attempt {search_attempts}: Looking for {current_search_limit} videos to collect {search_count} candidates"
                if total_excluded_count > 0:
                    search_msg += f" (accounting for {total_excluded_count} excluded IDs)"
                self.logger.debug(search_msg)
                
                videos = self.search_videos(query, current_search_limit)
                
                if not videos:
                    self.logger.warning("No videos found for the given query")
                    break
                
                # Filter out duplicates from previous searches and existing JSON files
                new_videos = []
                existing_ids = {v.get('id') for v in all_candidate_videos}
                for video in videos:
                    video_id = video.get('id')
                    # Check against multiple sources of duplicates
                    if video_id and video_id not in existing_ids and video_id not in existing_video_ids_in_json:
                        new_videos.append(video)
                        all_candidate_videos.append(video)
                    elif video_id in existing_video_ids_in_json:
                        self.logger.debug(f"Video {video_id} already exists in JSON files, skipping")
                
                if not new_videos:
                    self.logger.debug(f"No new videos found in search attempt {search_attempts} - all were duplicates")
                    break
                
                self.logger.debug(f"Found {len(new_videos)} new videos in search attempt {search_attempts}")
                
                attempt_filtered_count = 0
                valid_candidates = []
                for video in new_videos:
                    if self.should_filter_video(video):
                        attempt_filtered_count += 1
                        total_filtered_count += 1
                        # Remove from all_candidate_videos since it was filtered out
                        if video in all_candidate_videos:
                            all_candidate_videos.remove(video)
                        continue
                    else:
                        valid_candidates.append(video)
                
                if attempt_filtered_count > 0:
                    self.logger.debug(f"Filtered out {attempt_filtered_count} videos in search attempt {search_attempts}")
                
                self.logger.debug(f"Now have {len(all_candidate_videos)} valid candidate videos (target: {search_count})")
                
                # If we have enough valid candidates, we can stop searching
                if len(all_candidate_videos) >= search_count:
                    break
                
                # Increase multiplier for next attempt if we're still short
                videos_per_attempt_multiplier = videos_per_attempt_multiplier * 1.5
            
            # Phase 2: Apply sampling if enabled
            videos_to_process = all_candidate_videos[:search_count]  # Limit to search_count
            if self.sample_from and self.sample_from > count and len(videos_to_process) >= count:
                # Randomly sample the count from the candidate pool
                videos_to_process = random.sample(videos_to_process, count)
                print(f"Randomly sampled {len(videos_to_process)} videos from {len(all_candidate_videos)} candidates")
            else:
                # Take the first count videos
                videos_to_process = all_candidate_videos[:count]
                if self.sample_from and len(all_candidate_videos) < count:
                    self.logger.debug(f"Not enough candidates for effective sampling, using all {len(videos_to_process)} available videos")
            videos_to_process = videos_to_process[self.start_index-1:]
            
            # Final logging
            if total_filtered_count > 0:
                self.logger.debug(f"Total videos filtered out: {total_filtered_count}")
            
            if existing_video_ids_in_json:
                self.logger.debug(f"Total videos skipped as duplicates from existing JSON: {len(existing_video_ids_in_json)}")
            
            if ignore_list_size > 0:
                self.logger.debug(f"Total videos skipped from ignore list: {ignore_list_size}")
            
            if len(videos_to_process) < count:
                warning_msg = f"Warning: Could only find {len(videos_to_process)} videos that pass filters out of {count} requested"
                if total_excluded_count > 0:
                    warning_msg += f" (excluded {total_excluded_count} IDs from ignore list and existing JSON)"
                print(warning_msg)
            
            print(f"Creating JSON output for {len(videos_to_process)} videos...")
            
            json_data = self.create_json_output(videos_to_process, query)
            
            # Add sampling metadata to JSON if applicable
            metadata_info = {
                "generation_timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
                "search_attempts": search_attempts,
                "ignore_list_size": ignore_list_size,
                "existing_json_duplicates": len(existing_video_ids_in_json),
                "total_excluded_count": total_excluded_count
            }
            
            if self.sample_from:
                metadata_info["sampling_info"] = {
                    "sample_from": self.sample_from,
                    "requested_count": count,
                    "candidates_found": len(all_candidate_videos),
                    "final_count": len(videos_to_process),
                    "was_sampled": bool(self.sample_from > count and len(all_candidate_videos) >= count)
                }
            
            json_data["_metadata"] = metadata_info
            
            json_filepath = self.save_json_output(json_data, query)
            
            print(f"JSON output complete: {len(videos_to_process)} videos saved to {json_filepath}")
            
            if self.sample_from and len(all_candidate_videos) > 0:
                self.logger.debug(f"JSON sampling summary: Found {len(all_candidate_videos)} candidates, included {len(videos_to_process)} in final JSON")
            
            return len(videos_to_process)
            
        except Exception as e:
            self.logger.error(f"Error in JSON output mode: {e}")
            return 0

    def create_json_output(self, videos: List[Dict], query: str) -> Dict:
        """
        Create JSON dictionary structure for video metadata.
        
        Args:
            videos: List of video data dictionaries
            query: Search query used
            
        Returns:
            JSON dictionary with the requested structure
        """
        video_entries = []
        
        for video in videos:
            url = video.get('comp_url') or video.get('preview_url')
            if not url and video.get('id'):
                # Construct watermarked download URL if no URL is provided
                url = f'https://stock.adobe.com/Download/Watermarked/{video["id"]}'
            
            # Create simplified video entry with only id, caption, and url
            video_entry = {
                "id": video.get('id', ''),
                "caption": video.get('title', ''),
                "url": url or ''
            }
            
            video_entries.append(video_entry)
        
        json_output = {
            self.intended_label: {
                query: video_entries
            }
        }
        
        return json_output

    def save_json_output(self, json_data: Dict, query: str) -> str:
        """
        Save JSON data to file.
        
        Args:
            json_data: JSON dictionary to save
            query: Search query used (for filename)
            
        Returns:
            Path to saved JSON file
        """
        clean_query = re.sub(r'[^\w\s-]', '', query)  # Remove special characters
        clean_query = re.sub(r'[-\s]+', '_', clean_query)  # Replace spaces/hyphens with underscores
        clean_query = clean_query.lower().strip('_')  # Lowercase and remove leading/trailing underscores
        
        # Create filename with timestamp to avoid conflicts
        timestamp = time.strftime("%Y%m%d_%H%M%S", time.localtime())
        filename = f"{clean_query}.json"
        filepath = self.download_dir / filename
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(json_data, f, indent=2, ensure_ascii=False)
            self.logger.debug(f"JSON output saved to: {filepath}")
            return str(filepath)
        except Exception as e:
            self.logger.error(f"Failed to save JSON output: {e}")
            raise

    def add_metadata_to_ignore_list(self, metadata_file_path: str) -> bool:
        """
        Add video IDs from a metadata file to the ignore list.
        
        Args:
            metadata_file_path: Path to the metadata JSON file
            
        Returns:
            True if successful, False otherwise
        """
        if not self.ignore_manager:
            self.logger.error("Ignore list functionality not available. Make sure add_to_ignore_list.py is in the same directory.")
            return False
        
        try:
            metadata_path = Path(metadata_file_path)
            if not metadata_path.exists():
                self.logger.error(f"Metadata file not found: {metadata_path}")
                return False
            
            # Extract video IDs from metadata file using the same logic as the standalone script
            from add_to_ignore_list import extract_video_ids_from_metadata
            video_ids = extract_video_ids_from_metadata(metadata_path)
            
            if not video_ids:
                self.logger.warning("No video IDs found in metadata file")
                return True
            
            new_count = self.ignore_manager.add_video_ids(video_ids)
            
            if self.ignore_manager.save_ignore_list():
                self.logger.info(f"Added {new_count} new video IDs to ignore list from {metadata_path}")
                self.logger.info(f"   Total ignored video IDs: {self.ignore_manager.get_ignore_count()}")
                
                if new_count == 0:
                    self.logger.info("   (All video IDs were already in the ignore list)")
                return True
            else:
                self.logger.error("Failed to save ignore list")
                return False
                
        except Exception as e:
            self.logger.error(f"Error adding metadata to ignore list: {e}")
            return False


def main():
    parser = argparse.ArgumentParser(description='Adobe Stock Video Thumbnail Scraper (Authentication Required)')
    parser.add_argument('--query', '-q', help='Search query for videos')
    parser.add_argument('--count', '-c', type=int, default=10, help='Number of videos to download (default: 10)')
    parser.add_argument('--output', '-o', default='downloads', help='Output directory (default: downloads)')
    parser.add_argument('--delay', '-d', type=float, default=1.0, help='Delay between requests in seconds (default: 1.0)')
    parser.add_argument('--no-login', action='store_true', help='Skip browser-based authentication (may result in 401 errors)')
    parser.add_argument('--max-duration', type=int, help='Maximum video duration in seconds (excludes longer videos). Duration filtering will check video metadata before download if not available in search results.')
    parser.add_argument('--min-duration', type=int, help='Minimum video duration in seconds (excludes shorter videos). Duration filtering will check video metadata before download if not available in search results.')
    parser.add_argument('--max-size', type=str, help='Maximum video file size in bytes (excludes larger videos). Supports suffixes: K/KB (kilobytes), M/MB (megabytes), G/GB (gigabytes). Example: --max-size 50M for 50 megabytes.')
    parser.add_argument('--exclude-titles', nargs='*', help='Text patterns to exclude from video titles (case-insensitive)')
    parser.add_argument('--json-output', action='store_true', help='Create JSON dictionary instead of downloading videos')
    parser.add_argument('--intended-label', type=str, help='Label for JSON output structure (required when using --json-output)')
    parser.add_argument('--sample-from', type=int, help='Search for this many videos and randomly sample the requested count from them. Must be greater than --count. Useful for getting diverse/random results instead of just the first N videos found.')
    parser.add_argument('--no-ignore-list', action='store_true', help='Disable ignore list functionality - do not skip videos from the ignore_list directory')
    parser.add_argument('--max-pages', type=int, default=100, help='Maximum number of search result pages to check (default: 100). The scraper will dynamically calculate pages needed based on filter rates, but will not exceed this limit. Increase for queries with heavy filtering or large ignore lists.')
    parser.add_argument('--start', type=int, default=1, help='Start at the Nth video after extraction (1-based index, default: 1)')
    parser.add_argument('--exclude-ai-generated', action='store_true', help='Exclude AI-generated videos from results')
    parser.add_argument('--only-ai-generated', action='store_true', help='Include only AI-generated videos in results (mutually exclusive with --exclude-ai-generated)')
    parser.add_argument('--debug-html', action='store_true', help='Save HTML content from BeautifulSoup to text files for debugging (creates debug_html/ directory)')
    
    args = parser.parse_args()
    
    if not args.query:
        parser.error("--query must be specified")
    
    if args.json_output and not args.intended_label:
        parser.error("--intended-label is required when using --json-output")
    
    if args.exclude_ai_generated and args.only_ai_generated:
        parser.error("--exclude-ai-generated and --only-ai-generated are mutually exclusive")
    
    if args.sample_from is not None:
        if args.sample_from <= 0:
            parser.error("--sample-from must be a positive integer")
        if args.sample_from <= args.count:
            parser.error("--sample-from must be greater than --count for sampling to be effective")
    
    max_size_bytes = None
    if args.max_size:
        max_size_str = str(args.max_size).upper().strip()
        try:
            if max_size_str.endswith(('K', 'KB')):
                max_size_bytes = int(float(max_size_str.rstrip('KB'))) * 1024
            elif max_size_str.endswith(('M', 'MB')):
                max_size_bytes = int(float(max_size_str.rstrip('MB'))) * 1024 * 1024
            elif max_size_str.endswith(('G', 'GB')):
                max_size_bytes = int(float(max_size_str.rstrip('GB'))) * 1024 * 1024 * 1024
            else:
                max_size_bytes = int(float(max_size_str))
        except ValueError:
            parser.error(f"Invalid max-size value: {args.max_size}. Use a number optionally followed by K/KB, M/MB, or G/GB.")
    
    if args.start < 1:
        parser.error("--start must be a positive integer (1-based index)")
    
    # Create scraper instance (authentication enabled by default)
    use_auth = not args.no_login  # Reverse the logic - auth is default, --no-login disables it
    use_ignore_list = not args.no_ignore_list  # Reverse the logic - ignore list is default, --no-ignore-list disables it
    scraper = AdobeStockScraper(
        download_dir=args.output, 
        delay=args.delay, 
        use_auth=use_auth,
        max_duration_seconds=args.max_duration,
        min_duration_seconds=args.min_duration,
        max_size_bytes=max_size_bytes,
        exclude_title_patterns=args.exclude_titles or [],
        json_output=args.json_output,
        intended_label=args.intended_label,
        sample_from=args.sample_from,
        query=args.query,  # Pass query to enable query-specific ignore lists
        use_ignore_list=use_ignore_list,
        max_pages=args.max_pages,
        start_index=args.start,
        exclude_ai_generated=args.exclude_ai_generated,
        only_ai_generated=args.only_ai_generated,
        debug_html=args.debug_html
    )
    
    clean_query = re.sub(r'[^\w\s-]', '', args.query)
    clean_query = re.sub(r'[-\s]+', '_', clean_query)
    clean_query = clean_query.lower().strip('_')
    
    try:
        print(f"\n{'='*60}")
        print(f"ADOBE STOCK VIDEO {'JSON OUTPUT' if args.json_output else 'DOWNLOADER'}")
        print(f"{'='*60}")
        
        print(f"Query: '{args.query}'")
            
        print(f"Count: {args.count}")
        
        if args.sample_from:
            print(f"Sampling: {args.sample_from} → {args.count} videos")
        if args.json_output:
            print(f"Mode: JSON Output (label: '{args.intended_label}')")
        else:
            print(f"Mode: Download videos")
        
        filters = []
        if args.max_duration:
            filters.append(f"max {args.max_duration}s")
        if args.min_duration:
            filters.append(f"min {args.min_duration}s")
        if max_size_bytes:
            if max_size_bytes >= 1024 * 1024 * 1024:
                filters.append(f"max {max_size_bytes / (1024*1024*1024):.1f}GB")
            elif max_size_bytes >= 1024 * 1024:
                filters.append(f"max {max_size_bytes / (1024*1024):.1f}MB")
            else:
                filters.append(f"max {max_size_bytes / 1024:.1f}KB")
        if args.exclude_titles:
            filters.append(f"exclude: {args.exclude_titles}")
        if args.exclude_ai_generated:
            filters.append("exclude AI-generated")
        if args.only_ai_generated:
            filters.append("only AI-generated")
        
        if filters:
            print(f"Filters: {', '.join(filters)}")
        
        print(f"Output: {args.output}{('/' + clean_query) if not args.json_output else ''}")
        
        if use_auth:
            print("Authentication: Enabled")
        else:
            print("Authentication: Disabled")
        
        if use_ignore_list:
            print("Ignore List: Enabled")
        else:
            print("Ignore List: Disabled")
        
        print(f"{'='*60}")
        
        # Pass query to scraper
        successful = scraper.scrape_and_download(args.query, args.count)
        
        print(f"\n{'='*60}")
        if args.json_output:
            print(f"JSON OUTPUT COMPLETE")
            print(f"Videos processed: {successful}")
            print(f"File saved to: {args.output}/")
        else:
            print(f"DOWNLOAD COMPLETE")
            print(f"Videos downloaded: {successful}")
            print(f"Files saved to: {args.output}/{clean_query}/")
        print(f"{'='*60}")
        
    except KeyboardInterrupt:
        print(f"\n\n{'='*60}")
        print("INTERRUPTED BY USER")
        print(f"{'='*60}")
    except Exception as e:
        print(f"\n{'='*60}")
        print(f"ERROR: {e}")
        print(f"{'='*60}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main() 