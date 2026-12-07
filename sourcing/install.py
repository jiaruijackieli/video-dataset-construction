#!/usr/bin/env python3
"""
Installation script for YouTube Channel Video Downloader
"""

import subprocess
import sys
import os
from pathlib import Path


def check_python_version():
    """Check if Python version is compatible."""
    if sys.version_info < (3, 7):
        print("Python 3.7 or higher is required!")
        print(f"Current version: {sys.version}")
        return False
    print(f"Python version: {sys.version.split()[0]}")
    return True


def install_requirements():
    """Install required packages."""
    print("\nInstalling required packages...")
    
    try:
        print("Installing yt-dlp...")
        subprocess.run([sys.executable, "-m", "pip", "install", "yt-dlp"], check=True)
        
        if Path("requirements.txt").exists():
            print("Installing other requirements...")
            subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], check=True)
        
        print("All packages installed successfully!")
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"Error installing packages: {e}")
        return False


def test_installation():
    """Test if the installation works."""
    print("\nTesting installation...")
    
    try:
        result = subprocess.run(["yt-dlp", "--version"], 
                              capture_output=True, text=True, check=True)
        print(f"yt-dlp version: {result.stdout.strip()}")
        
        result = subprocess.run([sys.executable, "youtube_channel_downloader.py", "--help"], 
                              capture_output=True, text=True, check=True)
        print("Python script works correctly!")
        
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"Installation test failed: {e}")
        return False


def create_directories():
    """Create necessary directories."""
    print("\nCreating directories...")
    
    try:
        Path("downloads").mkdir(exist_ok=True)
        print("Created downloads directory")
        return True
    except Exception as e:
        print(f"Error creating directories: {e}")
        return False


def main():
    """Main installation function."""
    print("YouTube Channel Video Downloader - Installation")
    print("=" * 50)
    
    if not check_python_version():
        sys.exit(1)
    
    if not install_requirements():
        sys.exit(1)
    
    if not create_directories():
        sys.exit(1)
    
    if not test_installation():
        sys.exit(1)
    
    print("\nInstallation completed successfully!")
    print("\nUsage:")
    print("  Command line: python youtube_channel_downloader.py --help")
    print("  GUI: python youtube_downloader_gui.py")
    print("\nFor more information, see README.md")


if __name__ == "__main__":
    main() 