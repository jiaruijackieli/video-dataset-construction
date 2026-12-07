#!/usr/bin/env python3
"""
Directory Scanner for PizzaDeck
Scans the downloads directory and generates JSON structure for the frontend
"""

import os
import json
import pathlib
from typing import Dict, Any


class DirectoryScanner:
    def __init__(self):
        self.media_extensions = {
            '.gif', '.mp4', '.webm', '.jpg', '.jpeg', 
            '.png', '.mov', '.avi', '.mkv'
        }
    
    def scan_directory(self, dir_path: str, relative_path: str = '') -> Dict[str, Any]:
        """
        Recursively scan directory and return structure
        """
        result = {}
        
        try:
            items = os.listdir(dir_path)
            
            for item in items:
                full_path = os.path.join(dir_path, item)
                item_relative_path = f"{relative_path}/{item}" if relative_path else item
                
                if os.path.isdir(full_path):
                    sub_dir = self.scan_directory(full_path, item_relative_path)
                    if sub_dir:  # Only add if subdirectory has content
                        result[item] = sub_dir
                elif os.path.isfile(full_path):
                    # Check if it's a media file
                    ext = pathlib.Path(item).suffix.lower()
                    if ext in self.media_extensions:
                        result[item] = item  # Store filename as value
                        
        except Exception as e:
            print(f"Error scanning directory {dir_path}: {e}")
        
        return result
    
    def generate_directory_structure(self, downloads_path: str = None) -> Dict[str, Any]:
        """
        Generate the directory structure JSON
        """
        if downloads_path is None:
            # Default to the downloads directory in the current workspace
            downloads_path = os.path.join(os.getcwd(), 'downloads')
        
        if not os.path.exists(downloads_path):
            print(f"Downloads directory not found: {downloads_path}")
            return {}
        
        print(f"Scanning downloads directory: {downloads_path}")
        structure = self.scan_directory(downloads_path)
        
        # Create the output directory if it doesn't exist
        output_dir = os.path.join(os.getcwd(), 'assets', 'data')
        os.makedirs(output_dir, exist_ok=True)
        
        output_path = os.path.join(output_dir, 'directory-structure.json')
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(structure, f, indent=2, ensure_ascii=False)
        
        print(f"Directory structure saved to: {output_path}")
        print(f"Structure: {json.dumps(structure, indent=2)}")
        
        return structure


def main():
    """Main function to run the directory scanner"""
    scanner = DirectoryScanner()
    structure = scanner.generate_directory_structure()
    return structure


if __name__ == "__main__":
    main() 