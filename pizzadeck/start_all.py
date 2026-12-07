#!/usr/bin/env python3
"""
Start All Script for PizzaDeck
Automatically updates the frontend and starts the development server.
"""

import os
import sys
import time
import shutil
import argparse
import subprocess
import socket
from pathlib import Path
from directory_scanner import DirectoryScanner
import http.server
import socketserver


class ReusableTCPServer(socketserver.TCPServer):
    """Custom TCPServer that allows socket reuse"""
    allow_reuse_address = True
    allow_reuse_port = True


class SPAHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    """Custom HTTP request handler for Single Page Application routing"""
    
    def do_GET(self):
        from urllib.parse import urlparse
        parsed_url = urlparse(self.path)
        file_path = Path(parsed_url.path.lstrip('/'))
        
        # If the file exists, serve it normally
        if file_path.exists() and file_path.is_file():
            super().do_GET()
        else:
            # For routes that don't correspond to files, serve index.html
            self.path = '/index.html'
            super().do_GET()


class PizzaDeckBackend:
    def __init__(self):
        self.scanner = DirectoryScanner()
        self.workspace_path = Path.cwd()
        self.downloads_path = self.workspace_path / "downloads"
        self.output_path = self.workspace_path / "assets" / "data" / "directory-structure.json"
    
    def update_frontend(self):
        """Update the frontend with latest downloads directory structure"""
        print("Updating frontend with latest downloads directory...")
        
        if not self.downloads_path.exists():
            print(f"Downloads directory not found: {self.downloads_path}")
            print("Please ensure the downloads directory exists in the workspace.")
            return False
        
        try:
            structure = self.scanner.generate_directory_structure(str(self.downloads_path))
            
            if structure:
                print("Successfully updated frontend with latest directory structure")
                print(f"Scanned {self.downloads_path}")
                print(f"Updated {self.output_path}")
                
                total_files = self._count_files(structure)
                print(f"Found {total_files} media files")
                
                return True
            else:
                print("Failed to generate directory structure")
                return False
                
        except Exception as e:
            print(f"Error updating frontend: {e}")
            return False
    
    def _count_files(self, structure):
        """Count total files in the structure"""
        count = 0
        for key, value in structure.items():
            if isinstance(value, dict):
                count += self._count_files(value)
            else:
                count += 1
        return count
    
    def _is_port_in_use(self, port):
        """Check if a port is in use"""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(('localhost', port))
                return False
            except OSError:
                return True
    
    def start_web_server(self, port=8000):
        """Start a simple HTTP server to serve the frontend"""
        print(f"Starting web server on port {port}...")
        print(f"Open your browser to: http://localhost:{port}")
        print("Press Ctrl+C to stop the server")
        
        if self._is_port_in_use(port):
            print(f"Port {port} appears to be in use.")
            print("Attempting to start server anyway (socket reuse enabled)...")
        
        try:
            # Use the custom reusable server with SPA handler
            with ReusableTCPServer(("", port), SPAHTTPRequestHandler) as httpd:
                print(f"Server started successfully on port {port}")
                print("SPA routing enabled - all routes will serve index.html")
                httpd.serve_forever()
                
        except KeyboardInterrupt:
            print("\nServer stopped by user")
        except OSError as e:
            if "Address already in use" in str(e):
                print(f"Port {port} is still in use. Please try:")
                print(f"   1. Wait a few seconds and try again")
                print(f"   2. Use a different port: python start_all.py --server --port {port + 1}")
                print(f"   3. Check what's using the port: lsof -i :{port}")
            else:
                print(f"Error starting server: {e}")
        except Exception as e:
            print(f"Error starting server: {e}")
    
    def run(self, start_server=False, port=8000):
        """Main run method"""
        print("Starting PizzaDeck Backend...")
        print(f"Workspace: {self.workspace_path}")
        print(f"Downloads: {self.downloads_path}")
        print("-" * 50)
        
        success = self.update_frontend()
        
        if not success:
            print("Failed to update frontend. Exiting.")
            return False
        
        print("-" * 50)
        
        if start_server:
            self.start_web_server(port)
        else:
            print("Frontend updated successfully!")
            print("To start a web server, run: python start_all.py --server")
            print("Or specify a port: python start_all.py --server --port 8080")
        
        return True


def main():
    """Main function"""
    parser = argparse.ArgumentParser(description="PizzaDeck Backend - Update frontend and start server")
    parser.add_argument("--server", action="store_true", help="Start web server after updating frontend")
    parser.add_argument("--port", type=int, default=8000, help="Port for web server (default: 8000)")
    parser.add_argument("--downloads-path", type=str, help="Custom path to downloads directory")
    
    args = parser.parse_args()
    
    backend = PizzaDeckBackend()
    
    if args.downloads_path:
        backend.downloads_path = Path(args.downloads_path)
    
    success = backend.run(start_server=args.server, port=args.port)
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main() 