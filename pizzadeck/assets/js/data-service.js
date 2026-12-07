/**
 * Data Service for PizzaDeck
 * Handles video data management, filtering, and search
 */

class DataService {
  constructor() {
    this.videos = [];
    this.categories = [];
    this.contentHierarchy = [];
    this.contentScanner = new ContentScanner();
    this.filters = {
      category: null,
      search: '',
      tags: []
    };
  }

  async loadVideos() {
    // Load the actual directory structure from JSON file
    return new Promise(async (resolve) => {
      try {
        console.log('DataService: Starting to load videos...');
        
        console.log('DataService: Loading directory structure...');
        const directoryStructure = await this.contentScanner.loadDirectoryStructure();
        console.log('DataService: Directory structure loaded:', directoryStructure);
        
        console.log('DataService: Scanning directory structure...');
        const scanResult = this.contentScanner.scanDirectoryStructure(directoryStructure);
        console.log('DataService: Scan result hierarchy:', scanResult.hierarchy);
        console.log('DataService: Scan result videos:', scanResult.allVideos);
        
        this.contentHierarchy = scanResult.hierarchy;
        this.videos = scanResult.allVideos;
        this.categories = this.contentScanner.getAllCategories(this.contentHierarchy);
        
        console.log('DataService: Final hierarchy:', this.contentHierarchy);
        console.log('DataService: Final videos:', this.videos);
        console.log('DataService: Categories:', this.categories);
        
        resolve(this.videos);
      } catch (error) {
        console.error('DataService: Error loading videos:', error);
        this.contentHierarchy = [];
        this.videos = [];
        this.categories = [];
        console.log('DataService: Using fallback empty data');
        resolve(this.videos);
      }
    });
  }

  getVideos() {
    return this.videos;
  }

  getCategories() {
    return this.categories;
  }

  getContentHierarchy() {
    return this.contentHierarchy;
  }

  filterVideos(filters = {}) {
    let filteredVideos = [...this.videos];

    if (filters.category && filters.category !== 'all') {
      filteredVideos = filteredVideos.filter(video => 
        video.category === filters.category
      );
    }

    if (filters.search) {
      const searchTerm = filters.search.toLowerCase();
      filteredVideos = filteredVideos.filter(video =>
        video.title.toLowerCase().includes(searchTerm) ||
        video.description.toLowerCase().includes(searchTerm) ||
        video.tags.some(tag => tag.toLowerCase().includes(searchTerm))
      );
    }

    if (filters.tags && filters.tags.length > 0) {
      filteredVideos = filteredVideos.filter(video =>
        filters.tags.some(tag => video.tags.includes(tag))
      );
    }

    return filteredVideos;
  }

  searchVideos(query) {
    if (!query.trim()) {
      return this.videos;
    }

    const searchTerm = query.toLowerCase();
    return this.videos.filter(video =>
      video.title.toLowerCase().includes(searchTerm) ||
      video.description.toLowerCase().includes(searchTerm) ||
      video.tags.some(tag => tag.toLowerCase().includes(searchTerm))
    );
  }

  getVideoById(id) {
    return this.videos.find(video => video.id == id);
  }

  getVideosByCategory(category) {
    return this.videos.filter(video => video.category === category);
  }

  getVideosByPath(path) {
    return this.contentScanner.getVideosFromPath(this.contentHierarchy, path);
  }

  getAllTags() {
    const allTags = new Set();
    this.videos.forEach(video => {
      video.tags.forEach(tag => allTags.add(tag));
    });
    return Array.from(allTags).sort();
  }

  getRelatedVideos(videoId, limit = 4) {
    const currentVideo = this.getVideoById(videoId);
    if (!currentVideo) return [];

    // Find videos with similar tags or same category
    const related = this.videos
      .filter(video => video.id !== videoId)
      .map(video => {
        const commonTags = video.tags.filter(tag => 
          currentVideo.tags.includes(tag)
        ).length;
        const sameCategory = video.category === currentVideo.category ? 1 : 0;
        return {
          ...video,
          relevance: commonTags + sameCategory
        };
      })
      .filter(video => video.relevance > 0)
      .sort((a, b) => b.relevance - a.relevance)
      .slice(0, limit)
      .map(video => {
        const { relevance, ...videoData } = video;
        return videoData;
      });

    return related;
  }

  /**
   * Get all videos from a specific category path in the hierarchy
   */
  getVideosFromHierarchyPath(path) {
    console.log('getVideosFromHierarchyPath called with path:', path);
    console.log('Current hierarchy:', JSON.stringify(this.contentHierarchy, null, 2));
    const videos = this.contentScanner.getVideosFromPath(this.contentHierarchy, path);
    console.log('Videos found for path:', path, videos);
    return videos;
  }

  /**
   * Get the full hierarchy for sidebar rendering
   */
  getSidebarHierarchy() {
    return this.contentHierarchy;
  }

  /**
   * Get all videos from a specific lighting category
   */
  getVideosFromCategory(categoryPath) {
    // Map category paths to the actual directory structure
    const categoryMap = {
      'front_light': 'lighting/front_light',
      'right_side_light': 'lighting/right_side_light',
      'mixed_light_direction': 'lighting/mixed_light_direction',
      'ambient_light': 'lighting/ambient_light'
    };
    
    const fullPath = categoryMap[categoryPath];
    if (!fullPath) {
      console.warn('Unknown category path:', categoryPath);
      return [];
    }
    
    return this.getVideosFromHierarchyPath(fullPath);
  }
}

// Export for use in other modules
window.DataService = DataService; 