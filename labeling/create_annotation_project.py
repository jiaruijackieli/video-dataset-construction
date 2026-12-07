#!/usr/bin/env python3
"""
Script to create a Label Pizza annotation project from a directory of videos.

This script will:
1. Scan a directory for video files + query_metadata.json
2. Upload videos to Hugging Face dataset (jackieyayqli/vqascore/tiffany/folder_name/)
3. Create an annotation project with the folder name as project name
4. Have a option called --labels which you can add strings of text and it adds those as labeling options
5. Put the project in a project group called "adobe"
6. Use Hugging Face URLs

Prerequisites:
    - Label Pizza must be installed with all dependencies
    - Database must be initialized
    - Database URL must be configured in environment variables
    - Hugging Face authentication set up

Usage:
    python create_annotation_project.py --video-dir /path/to/videos --database-url-name DBURL [--labels "label1" "label2" "label3"] [--hf-token TOKEN]

Example:
    python create_annotation_project.py --video-dir /path/to/holy_videos --database-url-name DBURL --labels "holy" "not_holy" "unsure"
    # This will upload videos to: jackieyayqli/vqascore/tiffany/holy_videos/

Setup HF authentication:
    huggingface-cli login
"""

import argparse
import os
import sys
import json
from pathlib import Path
from typing import Dict, List, Optional

# Add the label_pizza directory to the path so we can import modules
sys.path.insert(0, str(Path(__file__).parent / "label_pizza"))

try:
    from huggingface_hub import HfApi, login, create_repo
except ImportError:
    print("Error: huggingface_hub not installed. Run: pip install huggingface_hub")
    sys.exit(1)

try:
    from label_pizza.db import init_database, SessionLocal
    from label_pizza.sync_utils import (
        sync_videos,
        sync_users,
        sync_question_groups,
        sync_schemas,
        sync_projects,
        sync_project_groups,
        sync_users_to_projects,
        sync_annotations
    )
except ImportError as e:
    print(f"Error importing Label Pizza modules: {e}", file=sys.stderr)
    print("\nPlease ensure that:", file=sys.stderr)
    print("1. You are in the Label Pizza project directory", file=sys.stderr)
    print("2. All dependencies are installed (pip install -e .)", file=sys.stderr)
    print("3. The database is properly configured", file=sys.stderr)
    sys.exit(1)

VIDEO_EXTENSIONS = {'.mp4', '.avi', '.mov', '.mkv', '.wmv', '.flv', '.webm', '.m4v', '.3gp', '.ogv'}

def upload_videos_to_huggingface(
    video_dir: str,
    dataset_repo: str = "jackieyayqli/vqascore",
    subfolder: str = "tiffany",
    token: Optional[str] = None
) -> Dict[str, str]:
    """
    Upload video files from a local directory to Hugging Face dataset using upload_folder.
    
    Args:
        video_dir: Local directory containing video files
        dataset_repo: Hugging Face dataset repository (format: username/dataset-name)
        subfolder: Subfolder within the dataset to upload to
        token: Hugging Face API token (if None, will try to use cached token)
        
    Returns:
        Dictionary mapping local filenames to Hugging Face URLs
    """
    if token:
        login(token=token)
    
    api = HfApi()
    video_dir_path = Path(video_dir)
    
    if not video_dir_path.exists():
        raise ValueError(f"Video directory does not exist: {video_dir}")
    
    video_files = []
    for file_path in video_dir_path.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in VIDEO_EXTENSIONS:
            video_files.append(file_path)
    
    if not video_files:
        print(f"No video files found in {video_dir}")
        return {}
    
    print(f"Found {len(video_files)} video files to upload to {dataset_repo}")
    
    # Try to create the repository if it doesn't exist
    try:
        api.create_repo(repo_id=dataset_repo, repo_type="dataset", exist_ok=True)
        print(f"Dataset repository {dataset_repo} is ready")
    except Exception as e:
        print(f"Could not create/verify repository: {e}")
    
    print(f"Uploading to subfolder: {subfolder}/")
    
    try:
        # Upload the entire folder to the specified subfolder
        print("Uploading folder to Hugging Face (this may take a while for large files)...")
        
        api.upload_folder(
            folder_path=str(video_dir_path),
            repo_id=dataset_repo,
            repo_type="dataset",
            path_in_repo=subfolder,
            allow_patterns=["*.mp4", "*.avi", "*.mov", "*.mkv", "*.wmv", "*.flv", "*.webm", "*.m4v", "*.3gp", "*.ogv"]
        )
        
        print(f"Successfully uploaded folder to {dataset_repo}/{subfolder}")
        
    except Exception as e:
        print(f"Failed to upload folder: {e}")
        raise
    
    file_url_mapping = {}
    for video_file in video_files:
        path_in_repo = f"{subfolder}/{video_file.name}"
        hf_url = f"https://huggingface.co/datasets/{dataset_repo}/resolve/main/{path_in_repo}"
        file_url_mapping[video_file.name] = hf_url
    
    print(f"Successfully uploaded {len(file_url_mapping)} videos to {dataset_repo}/{subfolder}")
    return file_url_mapping

def get_video_files(directory: Path) -> list:
    """
    Scan directory for video files and return list of video file paths.
    
    Args:
        directory: Path to directory containing videos
        
    Returns:
        List of video file paths
    """
    video_files = []
    
    if not directory.exists():
        raise ValueError(f"Directory does not exist: {directory}")
    
    if not directory.is_dir():
        raise ValueError(f"Path is not a directory: {directory}")
    
    for file_path in directory.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in VIDEO_EXTENSIONS:
            video_files.append(file_path)
    
    if not video_files:
        raise ValueError(f"No video files found in directory: {directory}")
    
    return sorted(video_files)

def load_query_metadata(directory: Path) -> Dict:
    """
    Load query_metadata.json from the directory.
    
    Args:
        directory: Path to directory containing query_metadata.json
        
    Returns:
        Dictionary containing metadata
    """
    metadata_file = directory / "query_metadata.json"
    if not metadata_file.exists():
        raise ValueError(f"query_metadata.json not found in {directory}")
    
    try:
        with open(metadata_file, 'r') as f:
            metadata = json.load(f)
        print(f"Loaded query metadata: {metadata.get('query', 'Unknown query')}")
        return metadata
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in query_metadata.json: {e}")

def sanitize_project_name(name: str) -> str:
    """
    Sanitize project name to be database-friendly.
    
    Args:
        name: Raw project name
        
    Returns:
        Sanitized project name
    """
    import re
    # Replace non-alphanumeric characters with underscores
    sanitized = re.sub(r'[^a-zA-Z0-9_]', '_', name)
    sanitized = re.sub(r'_+', '_', sanitized)
    sanitized = sanitized.strip('_')
    return sanitized

def get_existing_adobe_projects():
    """Get list of existing adobe projects."""
    from label_pizza.db import SessionLocal
    if SessionLocal is None:
        print("Warning: Database session not available, assuming no existing adobe projects")
        return []
    
    try:
        with SessionLocal() as session:
            from label_pizza.services import ProjectGroupService
            try:
                group = ProjectGroupService.get_project_group_by_name("adobe", session)
                # Get the group details which includes projects
                group_details = ProjectGroupService.get_project_group_by_id(group.id, session)
                project_names = [p["name"] for p in group_details["projects"]]
                print(f"Found {len(project_names)} existing projects in adobe group: {project_names}")
                return project_names
            except ValueError:
                # Group doesn't exist
                print("No existing 'adobe' project group found, will create new one")
                return []
    except Exception as e:
        print(f"Error getting existing adobe projects: {e}")
        print("This could cause existing projects to be moved to 'Unassigned'!")
        print("Stopping execution to prevent data loss")
        raise RuntimeError(f"Failed to safely get existing adobe projects: {e}")

def create_annotation_project(
    video_dir: str, 
    database_url_name: str, 
    labels: List[str],
    hf_token: Optional[str] = None
):
    """
    Create an annotation project from a directory of videos using Hugging Face URLs.
    
    Args:
        video_dir: Path to directory containing videos
        database_url_name: Name of database URL in environment variables
        labels: List of label options for annotation
        hf_token: Optional Hugging Face API token
    """
    video_dir_path = Path(video_dir)
    raw_project_name = video_dir_path.name
    project_name = sanitize_project_name(raw_project_name)
    
    if raw_project_name != project_name:
        print(f"Project name sanitized: '{raw_project_name}' → '{project_name}'")
    
    print(f"Creating annotation project '{project_name}' from directory: {video_dir}")
    print(f"Labels: {labels}")
    
    print("Loading query metadata...")
    query_metadata = load_query_metadata(video_dir_path)
    query = query_metadata.get('query', 'unknown')
    video_title_mappings = query_metadata.get('video_title_mappings', {})
    
    print("Initializing database connection...")
    try:
        init_database(database_url_name)
    except Exception as e:
        raise ValueError(f"Failed to initialize database: {e}")
    
    print("Scanning for video files...")
    video_files = get_video_files(video_dir_path)
    print(f"Found {len(video_files)} video files")
    
    print(f"\nUploading videos to Hugging Face...")
    try:
        video_url_mapping = upload_videos_to_huggingface(
            video_dir=video_dir,
            subfolder=f"tiffany/{raw_project_name}",
            token=hf_token
        )
        
        if not video_url_mapping:
            raise ValueError("No videos were successfully uploaded")
            
    except Exception as e:
        print(f"Error during Hugging Face upload: {e}")
        import traceback
        traceback.print_exc()
        raise
    
    # Check for existing adobe projects BEFORE creating anything
    print("Checking for existing adobe projects...")
    try:
        existing_projects = get_existing_adobe_projects()
        
        if project_name in existing_projects:
            print(f"Project '{project_name}' already exists in adobe group!")
            response = input(f"Do you want to continue and update the existing project? (y/N): ").lower().strip()
            if response not in ['y', 'yes']:
                print("Stopping execution to avoid overwriting existing project")
                return
            print(f"Continuing with update of existing project '{project_name}'")
        
    except Exception as e:
        print(f"Error getting existing projects: {e}")
        import traceback
        traceback.print_exc()
        raise
    
    # 1. Create videos data with Hugging Face URLs
    print("Creating videos data with Hugging Face URLs...")
    videos_data = []
    for video_file in video_files:
        video_uid = sanitize_project_name(video_file.name)
        if video_uid != video_file.name:
            print(f"Video UID sanitized: '{video_file.name}' → '{video_uid}'")
        
        if video_file.name in video_url_mapping:
            video_url = video_url_mapping[video_file.name]
        else:
            print(f"Warning: No HF URL found for {video_file.name}, skipping...")
            continue
        
        # Get video title from metadata if available
        video_title = video_title_mappings.get(video_file.stem, video_file.name)
        
        videos_data.append({
            "video_uid": video_uid,
            "url": video_url,
            "is_active": True,
            "metadata": {
                "original_path": str(video_file),
                "original_filename": video_file.name,
                "file_size": video_file.stat().st_size,
                "annotation_project": True,
                "huggingface_url": video_url,
                "uploaded_to_hf": True,
                "served_from": "huggingface",
                "query": query,
                "video_title": video_title,
                "query_metadata": query_metadata
            }
        })
    
    if not videos_data:
        raise ValueError("No videos available for project creation")
    
    # 2. Create annotator user (if it doesn't exist, sync_users will handle it gracefully)
    print("Creating/updating annotator user...")
    users_data = [{
        "user_id": "annotator",
        "email": "annotator@adobe.local",
        "password": "annotator123",
        "user_type": "human",
        "is_active": True
    }]
    
    # 3. Create annotation question group
    print("Creating annotation question group...")
    question_groups_data = [{
        "title": f"Annotation_{project_name}",
        "display_title": f"Annotate {project_name}",
        "description": f"Annotation task for videos related to query: {query}",
        "is_reusable": False,
        "is_auto_submit": False,
        "verification_function": None,
        "questions": [{
            "text": f"Classify this video based on the query: {query}",
            "display_text": f"Classify this video based on the query: {query}",
            "qtype": "single",
            "options": labels,
            "display_values": labels,
            "option_weights": [1.0] * len(labels),
            "default_option": None
        }]
    }]
    
    # 4. Create annotation schema
    print("Creating annotation schema...")
    schemas_data = [{
        "schema_name": f"Annotation_Schema_{project_name}",
        "question_group_names": [f"Annotation_{project_name}"],
        "instructions_url": None,
        "has_custom_display": False,
        "is_active": True
    }]
    
    # 5. Create annotation project
    print("Creating annotation project...")
    projects_data = [{
        "project_name": project_name,
        "description": f"Annotation project for {query} videos",
        "schema_name": f"Annotation_Schema_{project_name}",
        "videos": [v["video_uid"] for v in videos_data],
        "is_active": True
    }]
    
    # 6. Create/update project group - PRESERVE EXISTING PROJECTS
    print("Creating/updating project group...")
    # Make sure we don't accidentally remove existing projects
    all_adobe_projects = existing_projects[:]  # Make a copy
    if project_name not in all_adobe_projects:
        all_adobe_projects.append(project_name)
        print(f"Adding '{project_name}' to adobe group with {len(existing_projects)} existing projects")
    else:
        print(f"Project '{project_name}' already in adobe group, updating in place")
    
    project_groups_data = [{
        "project_group_name": "adobe",
        "description": "Projects for Adobe video annotation tasks",
        "projects": all_adobe_projects
    }]
    
    # 7. Create assignment
    print("Creating project assignment...")
    assignments_data = [{
        "user_name": "annotator",
        "project_name": project_name,
        "role": "annotator",
        "user_weight": 1.0,
        "is_active": True
    }]
    
    print("\nSyncing data to Label Pizza database...")
    print(f"Adobe group will contain {len(all_adobe_projects)} projects: {all_adobe_projects}")
    
    try:
        sync_videos(videos_data=videos_data)
        sync_users(users_data=users_data)
        sync_question_groups(question_groups_data=question_groups_data)
        sync_schemas(schemas_data=schemas_data)
        sync_projects(projects_data=projects_data)
        sync_project_groups(project_groups_data=project_groups_data)
        sync_users_to_projects(assignments_data=assignments_data)
        
        print(f"\nAnnotation project '{project_name}' created successfully!")
        print(f"Created project with {len(videos_data)} videos")
        print(f"Labels: {labels}")
        print(f"Added to 'adobe' project group (now contains {len(all_adobe_projects)} projects)")
        print(f"Videos uploaded to: jackieyayqli/vqascore/tiffany/{raw_project_name}/")
        print(f"Query: {query}")
        
        print(f"\nNext steps:")
        print(f"1. Launch Label Pizza: streamlit run label_pizza/label_pizza_app.py -- --database-url-name {database_url_name}")
        print(f"2. Navigate to Review → adobe → {project_name}")
        print(f"3. Start annotating videos")
        
    except Exception as e:
        print(f"Error syncing data to database: {e}")
        raise

def main():
    parser = argparse.ArgumentParser(
        description="Create Label Pizza annotation project with Hugging Face upload",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python create_annotation_project.py --video-dir /path/to/videos --database-url-name DBURL --labels "positive" "negative" "neutral"
  python create_annotation_project.py --video-dir /path/to/holy_videos --database-url-name DBURL --labels "holy" "not_holy" "unsure" --hf-token YOUR_TOKEN

What happens:
  - Videos from /path/to/videos/ get uploaded to jackieyayqli/vqascore/tiffany/videos/
  - Videos from /path/to/holy_videos/ get uploaded to jackieyayqli/vqascore/tiffany/holy_videos/
  - Creates annotation project with custom labels
  - Uses query_metadata.json for additional context

Setup:
  1. Install dependencies: pip install -e .
  2. Set up HF auth: huggingface-cli login
  3. Initialize database: python label_pizza/init_or_reset_db.py --mode init --database-url-name DBURL --email admin@example.com --password admin123 --user-id "Admin"

Benefits:
  - No local server needed (uses Hugging Face)
  - Videos persist even when machine is off
  - Better sharing and collaboration
  - Automatic cloud backup
  - Organized by folder name in HF dataset
  - Uses query metadata for context

Video formats supported: .mp4, .avi, .mov, .mkv, .wmv, .flv, .webm, .m4v, .3gp, .ogv
        """
    )
    
    parser.add_argument(
        "--video-dir",
        required=True,
        help="Path to directory containing video files and query_metadata.json"
    )
    
    parser.add_argument(
        "--database-url-name",
        required=True,
        help="Name of the database URL environment variable (e.g., DBURL)"
    )
    
    parser.add_argument(
        "--labels",
        nargs="+",
        required=True,
        help="List of label options for annotation (e.g., 'positive' 'negative' 'neutral')"
    )
    
    parser.add_argument(
        "--hf-token",
        help="Hugging Face API token (optional if using cached token from huggingface-cli login)"
    )
    
    args = parser.parse_args()
    
    try:
        create_annotation_project(args.video_dir, args.database_url_name, args.labels, args.hf_token)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main() 