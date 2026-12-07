/**
 * Content Scanner for PizzaDeck
 * Scans directory structures and converts them into hierarchical data
 */

class ContentScanner {
  constructor() {
    this.videoExtensions = ['.mp4', '.webm', '.mov', '.avi', '.mkv'];
    this.imageExtensions = ['.jpg', '.jpeg', '.png', '.gif', '.webp'];
  }

  /**
   * Convert folder name to display name
   * e.g., "camera_lighting" -> "Camera Lighting"
   */
  formatDisplayName(folderName) {
    return folderName
      .split('_')
      .map(word => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ');
  }

  /**
   * Check if a file is a video
   */
  isVideoFile(filename) {
    const extension = filename.toLowerCase().substring(filename.lastIndexOf('.'));
    return this.videoExtensions.includes(extension);
  }

  /**
   * Check if a file is an image
   */
  isImageFile(filename) {
    const extension = filename.toLowerCase().substring(filename.lastIndexOf('.'));
    return this.imageExtensions.includes(extension);
  }

  /**
   * Generate video metadata from file path
   */
  generateVideoMetadata(filePath, relativePath) {
    const filename = filePath.split('/').pop();
    const nameWithoutExt = filename.substring(0, filename.lastIndexOf('.'));
    const extension = filename.toLowerCase().substring(filename.lastIndexOf('.'));
    
    const title = nameWithoutExt
      .split('_')
      .map(word => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ');

    const pathParts = relativePath.split('/');
    const tags = pathParts.slice(0, -1).map(part => 
      part.split('_').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')
    );

    // Determine if this is an image or video
    const isImage = this.isImageFile(filename);
    
    return {
      id: this.generateId(filePath),
      title: title,
      filename: filename,
      videoSrc: isImage ? `/downloads/${relativePath}` : `/downloads/${relativePath}`,
      webmSrc: isImage ? `/downloads/${relativePath}` : `/downloads/${relativePath.replace('.mp4', '.webm')}`,
      tags: tags,
      description: `${title} from ${tags.join(' > ')}`,
      category: tags[0] || 'Uncategorized',
      isImage: isImage
    };
  }

  /**
   * Generate unique ID for a file
   */
  generateId(filePath) {
    // Simple hash function for generating IDs
    let hash = 0;
    for (let i = 0; i < filePath.length; i++) {
      const char = filePath.charCodeAt(i);
      hash = ((hash << 5) - hash) + char;
      hash = hash & hash; // Convert to 32-bit integer
    }
    return Math.abs(hash);
  }

  /**
   * Scan directory structure and convert to hierarchical data
   */
  scanDirectoryStructure(directoryData) {
    const hierarchy = [];
    const allVideos = [];

    for (const [dirName, dirContent] of Object.entries(directoryData)) {
      const category = this.formatDisplayName(dirName);
      const categoryNode = {
        name: category,
        path: dirName,
        children: [],
        videos: [],
        type: 'category'
      };

      // Recursively process subdirectories
      this.processDirectory(dirContent, dirName, categoryNode, allVideos);

      if (categoryNode.children.length > 0 || categoryNode.videos.length > 0) {
        hierarchy.push(categoryNode);
      }
    }

    return {
      hierarchy: hierarchy,
      allVideos: allVideos
    };
  }

  /**
   * Recursively process directory content
   */
  processDirectory(content, currentPath, parentNode, allVideos) {
    for (const [name, item] of Object.entries(content)) {
      if (typeof item === 'object' && item !== null) {
        // This is a directory
        const displayName = this.formatDisplayName(name);
        const childNode = {
          name: displayName,
          path: `${currentPath}/${name}`,
          children: [],
          videos: [],
          type: 'subcategory'
        };

        // Recursively process subdirectory
        this.processDirectory(item, `${currentPath}/${name}`, childNode, allVideos);

        if (childNode.children.length > 0 || childNode.videos.length > 0) {
          parentNode.children.push(childNode);
        }
      } else if (typeof item === 'string') {
        // This is a file
        if (this.isVideoFile(name) || this.isImageFile(name)) {
          const videoMetadata = this.generateVideoMetadata(name, `${currentPath}/${name}`);
          parentNode.videos.push(videoMetadata);
          allVideos.push(videoMetadata);
        }
      }
    }
  }

  /**
   * Load directory structure from JSON file
   */
  async loadDirectoryStructure() {
    try {
      const response = await fetch('/assets/data/directory-structure.json');
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }
      const directoryData = await response.json();
      return directoryData;
    } catch (error) {
      console.error('Error loading directory structure:', error);
      return this.getSampleDirectoryStructure();
    }
  }

  /**
   * Get sample directory structure for the application (fallback)
   */
  getSampleDirectoryStructure() {
    return {
      lighting: {
        front_light: {
          'f1.gif': 'f1.gif',
          'f2.gif': 'f2.gif',
          'f3.gif': 'f3.gif',
          'unnamed.gif': 'unnamed.gif',
          'c7Gwd5Bzr7k_54150_54600.gif': 'c7Gwd5Bzr7k_54150_54600.gif',
          '6303.0.17.gif': '6303.0.17.gif'
        },
        right_side_light: {
          'r1.gif': 'r1.gif',
          'r2.gif': 'r2.gif',
          'r3.gif': 'r3.gif',
          'r4.gif': 'r4.gif',
          'r5.gif': 'r5.gif',
          'r6.gif': 'r6.gif',
          'r7.gif': 'r7.gif'
        },
        mixed_light_direction: {
          'm1.gif': 'm1.gif',
          'm2.gif': 'm2.gif',
          'm3.gif': 'm3.gif',
          'm5.gif': 'm5.gif',
          'm6.gif': 'm6.gif',
          '0sMUF4ULb14_20250_20490.0.0.gif': '0sMUF4ULb14_20250_20490.0.0.gif',
          '7aRChtt7SVU_2550_3630.1.gif': '7aRChtt7SVU_2550_3630.1.gif'
        },
        ambient_light: {
          'd1.gif': 'd1.gif',
          'd2.gif': 'd2.gif',
          'd3.gif': 'd3.gif',
          'd4.gif': 'd4.gif',
          'd5.gif': 'd5.gif',
          '38855d1bdc38ecd9b0f44c18c7f0007f24fc1071aa86ef3b2a7b21457f3a39fe.0.gif': '38855d1bdc38ecd9b0f44c18c7f0007f24fc1071aa86ef3b2a7b21457f3a39fe.0.gif',
          '1018.1.7.gif': '1018.1.7.gif'
        }
      }
    };
  }

  /**
   * Get all videos from a specific category path
   */
  getVideosFromPath(hierarchy, path) {
    console.log('getVideosFromPath called with path:', path);
    console.log('Hierarchy structure:', JSON.stringify(hierarchy, null, 2));
    
    const pathParts = path.split('/');
    console.log('Path parts:', pathParts);
    let current = hierarchy;
    let foundItem = null;

    for (const part of pathParts) {
      console.log('Looking for part:', part);
      console.log('Current level items:', current.map(item => ({name: item.name, path: item.path})));
      
      // Find the item with matching name or path (case-insensitive)
      const found = current.find(item => {
        // Check if the item's name matches (formatted display name)
        const nameMatch = item.name.toLowerCase() === part.toLowerCase() || 
                         item.name.toLowerCase().replace(/\s+/g, '_') === part.toLowerCase();
        
        // Check if the item's path matches (original directory name)
        const pathMatch = item.path.toLowerCase() === part.toLowerCase();
        
        // Check if the item's path ends with the part (for subdirectories)
        const pathEndsWith = item.path.toLowerCase().endsWith('/' + part.toLowerCase()) ||
                            item.path.toLowerCase() === part.toLowerCase();
        
        const matches = nameMatch || pathMatch || pathEndsWith;
        console.log(`Item "${item.name}" (path: "${item.path}") matches "${part}":`, matches);
        
        return matches;
      });
      
      if (found) {
        console.log('Found matching item:', found);
        foundItem = found;
        current = found.children;
      } else {
        console.log(`Path part "${part}" not found in hierarchy:`, current.map(item => ({name: item.name, path: item.path})));
        return [];
      }
    }

    const videos = foundItem ? foundItem.videos : [];
    console.log('Final videos found:', videos);
    return videos;
  }

  /**
   * Get all categories as a flat list
   */
  getAllCategories(hierarchy) {
    const categories = new Set();
    
    const extractCategories = (items) => {
      items.forEach(item => {
        categories.add(item.name);
        if (item.children.length > 0) {
          extractCategories(item.children);
        }
      });
    };

    extractCategories(hierarchy);
    return Array.from(categories);
  }
}

// Export for use in other modules
window.ContentScanner = ContentScanner; 