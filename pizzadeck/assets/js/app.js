/**
 * PizzaDeck - Main JavaScript Application
 * Handles routing, content loading, and user interactions
 */

class PizzaDeckApp {
  constructor() {
    this.router = new Router();
    this.dataService = new DataService();
    this.currentFilters = {
      category: 'all',
      search: '',
      tags: []
    };
    this.selectedPath = null;
    this.searchTimeout = null;
    this.init();
  }

  async init() {
    console.log('PizzaDeck App: Starting initialization...');
    
    try {
      console.log('Loading video data...');
      await this.dataService.loadVideos();
      console.log('Video data loaded successfully');
      
      console.log('Setting up routes...');
      this.setupRoutes();
      console.log('Routes setup complete');
      
      console.log('Setting up event listeners...');
      this.setupEventListeners();
      console.log('Event listeners setup complete');
      
      this.currentPage = 'home';
      
      // Check if we're on explore page - check both pathname and full URL
      const currentPath = window.location.pathname;
      const currentUrl = window.location.href;
      
      if (currentPath.includes('explore.html') || currentUrl.includes('explore.html')) {
        this.currentPage = 'explore';
        console.log('Detected explore page from URL:', currentUrl);
      }
      
      console.log('Rendering initial page...');
      this.renderPage();
      console.log('Initial page rendered');
      
      // Ensure DOM is fully ready before allowing interactions
      // This fixes the timing issue with the view mode buttons
      setTimeout(() => {
        console.log('Ensuring view mode buttons are ready...');
        this.ensureViewModeButtonsReady();
        console.log('App initialization complete!');
        
        const loadingElement = document.getElementById('loading');
        if (loadingElement) {
          loadingElement.style.display = 'none';
          console.log('Loading screen hidden');
        }
      }, 100);
      
    } catch (error) {
      console.error('Error during app initialization:', error);
      const appElement = document.getElementById('app');
      if (appElement) {
        appElement.innerHTML = `
          <div style="text-align: center; padding: 50px; color: white;">
            <h2>Error Loading PizzaDeck</h2>
            <p>There was an error loading the application.</p>
            <p>Please check the console for more details.</p>
            <button onclick="location.reload()" style="padding: 10px 20px; background: #ff6b6b; border: none; color: white; border-radius: 5px; cursor: pointer;">
              Reload Page
            </button>
          </div>
        `;
      }
    }
  }

  setupRoutes() {
    this.router.addRoute('/home', () => {
      this.currentPage = 'home';
      this.renderPage();
    });

    this.router.addRoute('/explore', () => {
      this.currentPage = 'explore';
      this.renderPage();
    });

    // Handle explore.html directly
    this.router.addRoute('/explore.html', () => {
      this.currentPage = 'explore';
      this.renderPage();
    });

    this.router.addRoute('/category/front-light', () => {
      this.currentPage = 'category';
      this.currentCategory = 'front_light';
      this.renderPage();
    });

    this.router.addRoute('/category/right-side-light', () => {
      this.currentPage = 'category';
      this.currentCategory = 'right_side_light';
      this.renderPage();
    });

    this.router.addRoute('/category/mixed-light-direction', () => {
      this.currentPage = 'category';
      this.currentCategory = 'mixed_light_direction';
      this.renderPage();
    });

    this.router.addRoute('/category/ambient-light', () => {
      this.currentPage = 'category';
      this.currentCategory = 'ambient_light';
      this.renderPage();
    });

    this.router.addRoute('/', () => {
      this.currentPage = 'home';
      this.renderPage();
    });
  }

  setupEventListeners() {
    document.addEventListener('click', (e) => {
      if (e.target.matches('.nav-link')) {
        e.preventDefault();
        const href = e.target.getAttribute('href');
        const text = e.target.textContent.trim();
        
        // Determine the path based on the link text
        let path;
        if (text === 'Explore') {
          path = '/explore';
        } else if (text === 'Home') {
          path = '/home';
        } else {
          path = href === '#' ? '/home' : href;
        }
        
        this.router.navigate(path);
      }
    });

    document.addEventListener('submit', (e) => {
      if (e.target.matches('.search-form')) {
        e.preventDefault();
        const searchInput = e.target.querySelector('.search-input');
        this.handleSearch(searchInput.value);
      }
    });

    document.addEventListener('click', (e) => {
      if (e.target.matches('.search-button')) {
        e.preventDefault();
        const searchForm = e.target.closest('.search-form');
        if (searchForm) {
          const searchInput = searchForm.querySelector('.search-input');
          this.handleSearch(searchInput.value);
        }
      }
    });

    document.addEventListener('input', (e) => {
      if (e.target.matches('.sidebar-search-input')) {
        // For sidebar search, we'll use the same redirect functionality
        // but we'll wait a bit to avoid too many redirects while typing
        if (this.searchTimeout) {
          clearTimeout(this.searchTimeout);
        }
        
        this.searchTimeout = setTimeout(() => {
          if (e.target.value.trim()) {
            this.handleSearch(e.target.value);
          }
        }, 1000); // Wait 1 second after user stops typing
      }
    });

    document.addEventListener('click', (e) => {
      if (e.target.matches('.sidebar-search-btn')) {
        e.preventDefault();
        const searchInput = e.target.closest('.sidebar-search').querySelector('.sidebar-search-input');
        if (searchInput && searchInput.value.trim()) {
          this.handleSearch(searchInput.value);
        }
      }
    });

    document.addEventListener('click', (e) => {
      if (e.target.matches('.category-item')) {
        this.handleCategoryChange(e.target.textContent);
      }
    });

    document.addEventListener('click', (e) => {
      if (e.target.matches('.view-mode-btn')) {
        console.log('View mode button clicked:', e.target.dataset.view);
        this.handleViewModeChange(e.target.dataset.view, e);
      }
    });

    document.addEventListener('click', (e) => {
      if (e.target.matches('.sidebar-heading')) {
        this.handleSidebarToggle(e.target);
      }
      
      if (e.target.closest('.sidebar-item')) {
        e.preventDefault(); // Prevent navigation
        this.handleSidebarItemClick(e.target.closest('.sidebar-item'));
      }
    });
  }

  handleSearch(query) {
    console.log('handleSearch called with query:', query);
    
    if (this.searchTimeout) {
      clearTimeout(this.searchTimeout);
    }
    
    // If there's a search query, navigate to explore page with search parameter
    if (query.trim()) {
      console.log('Navigating to explore page with search:', query.trim());
      const searchParam = encodeURIComponent(query.trim());
      this.router.navigate(`/explore?search=${searchParam}`);
      return;
    }
    
    // If no query, just navigate to explore page
    this.router.navigate('/explore');
  }

  handleCategoryChange(category) {
    // Handle "Show All" option
    if (category === 'Show All') {
      this.currentFilters.category = 'all';
    } else {
      this.currentFilters.category = category;
    }
    this.updateVideoGrid();
    this.updateCategoryButtons(category);
  }

  handleViewModeChange(mode, event) {
    console.log('View mode change triggered:', mode, event.target);
    
    const tagGrid = document.querySelector('.tag-grid');
    if (!tagGrid) {
      console.warn('Tag grid not found, view mode buttons may not be ready yet');
      return;
    }
    
    const allButtons = document.querySelectorAll('.view-mode-btn');
    console.log('Found view mode buttons:', allButtons.length);
    
    allButtons.forEach(btn => {
      btn.classList.remove('active');
    });
    event.target.classList.add('active');

    tagGrid.classList.remove('rows-view', 'list-view');
    if (mode === 'rows') {
      tagGrid.classList.add('rows-view');
      console.log('Applied rows view');
    } else if (mode === 'list') {
      tagGrid.classList.add('list-view');
      console.log('Applied list view');
    } else if (mode === 'shuffle') {
      this.shuffleVideoGrid();
      console.log('Applied shuffle view');
    } else if (mode === 'grid') {
      console.log('Applied grid view (default)');
    }
  }

  ensureViewModeButtonsReady() {
    const buttons = document.querySelectorAll('.view-mode-btn');
    console.log('View mode buttons ready check:', buttons.length, 'buttons found');
    
    // Only retry if we're on a page that should have view mode buttons
    const shouldHaveViewButtons = this.currentPage === 'explore' || this.currentPage === 'category';
    
    if (buttons.length === 0 && shouldHaveViewButtons) {
      console.warn('No view mode buttons found on explore/category page, retrying...');
      setTimeout(() => {
        this.ensureViewModeButtonsReady();
      }, 50);
      return;
    } else if (buttons.length === 0 && !shouldHaveViewButtons) {
      console.log('No view mode buttons expected on this page');
      return;
    }
    
    // Ensure the first button (grid view) is active by default
    const gridButton = document.querySelector('.view-mode-btn[data-view="grid"]');
    if (gridButton && !gridButton.classList.contains('active')) {
      gridButton.classList.add('active');
    }
    
    console.log('View mode buttons are ready for interaction');
  }

  handleSidebarToggle(heading) {
    const section = heading.closest('.sidebar-section');
    if (!section) return;
    
    const submenu = section.querySelector(':scope > .sidebar-submenu');
    const isExpanded = section.classList.contains('expanded');
    
    if (submenu) {
      if (isExpanded) {
        submenu.style.maxHeight = submenu.scrollHeight + 'px';
        void submenu.offsetHeight;
        submenu.style.maxHeight = '0px';
        section.classList.remove('expanded');
      } else {
        section.classList.add('expanded');
        const fullHeight = submenu.scrollHeight;
        submenu.style.maxHeight = fullHeight + 'px';
        
        const onTransitionEnd = (e) => {
          if (e.target === submenu) {
            submenu.style.maxHeight = 'none';
            submenu.removeEventListener('transitionend', onTransitionEnd);
          }
        };
        submenu.addEventListener('transitionend', onTransitionEnd);
      }
    } else {
      section.classList.toggle('expanded');
    }
  }

  handleSidebarItemClick(item) {
    const path = item.dataset.path;
    console.log('Sidebar item clicked:', item, 'Path:', path);
    if (path) {
      this.selectedPath = path;
      this.filterVideosByPath(path);
      this.updateSidebarSelection(path);
    }
  }

  filterVideosByPath(path) {
    const videos = this.dataService.getVideosFromHierarchyPath(path);
    this.updateVideoGridWithVideos(videos);
  }

  updateSidebarSelection(selectedPath) {
    document.querySelectorAll('.sidebar-item').forEach(item => {
      item.classList.remove('active');
    });
    
    // Add selection to current item, but only if it's a clickable item (not expandable)
    const selectedItem = document.querySelector(`[data-path="${selectedPath}"]`);
    if (selectedItem) {
      // Check if this item is expandable (has children) or clickable (no children)
      const parentSection = selectedItem.closest('.sidebar-section');
      if (parentSection) {
        // This is an expandable item, don't add active class
        return;
      }
      // This is a clickable item, add active class
      selectedItem.classList.add('active');
    }
  }

  updateVideoGrid() {
    const filteredVideos = this.dataService.filterVideos(this.currentFilters);
    const videoGrid = document.querySelector('.tag-grid');
    if (videoGrid) {
      videoGrid.innerHTML = this.renderVideoGrid(filteredVideos);
    }
  }

  updateVideoGridWithVideos(videos) {
    const videoGrid = document.querySelector('.tag-grid');
    if (videoGrid) {
      videoGrid.innerHTML = this.renderVideoGrid(videos);
    }
  }

  updateCategoryButtons(activeCategory) {
    document.querySelectorAll('.category-item').forEach(btn => {
      btn.classList.remove('active');
      // Handle "Show All" button
      if (btn.textContent === 'Show All' && this.currentFilters.category === 'all') {
        btn.classList.add('active');
      } else if (btn.textContent === activeCategory) {
        btn.classList.add('active');
      }
    });
  }

  shuffleVideoGrid() {
    const tagGrid = document.querySelector('.tag-grid');
    if (tagGrid) {
      const items = Array.from(tagGrid.children);
      for (let i = items.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [items[i], items[j]] = [items[j], items[i]];
      }
      items.forEach(item => tagGrid.appendChild(item));
    }
  }

  // Removed showVideoDetail and renderRelatedVideos

  renderPage() {
    const app = document.getElementById('app');
    
    console.log('renderPage called - currentPage:', this.currentPage, 'router route:', this.router.getCurrentRoute());
    
    if (this.currentPage === 'home' || this.currentPage === '/home') {
      console.log('Rendering home page');
      app.innerHTML = this.renderHomePage();
    } else if (this.currentPage === 'explore' || this.currentPage === '/explore') {
      console.log('Rendering explore page');
      app.innerHTML = this.renderExplorePage();
    } else if (this.currentPage === 'category' && this.currentCategory) {
      console.log('Rendering category page:', this.currentCategory);
      app.innerHTML = this.renderCategoryPage();
    } else {
      console.log('Falling back to home page');
      app.innerHTML = this.renderHomePage(); // Default fallback
    }

    const loading = document.getElementById('loading');
    if (loading) {
      loading.style.display = 'none';
    }
    
    // Ensure view mode buttons are properly initialized
    this.initializeViewModeButtons();
  }

  initializeViewModeButtons() {
    // Only initialize on pages that should have view mode buttons
    const shouldHaveViewButtons = this.currentPage === 'explore' || this.currentPage === 'category';
    if (!shouldHaveViewButtons) {
      return;
    }
    
    // Small delay to ensure DOM is fully rendered
    setTimeout(() => {
      const buttons = document.querySelectorAll('.view-mode-btn');
      console.log('Initializing view mode buttons:', buttons.length, 'found');
      
      if (buttons.length > 0) {
        const gridButton = document.querySelector('.view-mode-btn[data-view="grid"]');
        if (gridButton) {
          buttons.forEach(btn => btn.classList.remove('active'));
          gridButton.classList.add('active');
        }
        
        // Add click event listeners directly to buttons as backup
        buttons.forEach(button => {
          button.addEventListener('click', (e) => {
            console.log('Direct button click:', button.dataset.view);
            this.handleViewModeChange(button.dataset.view, e);
          });
        });
      }
    }, 50);
  }

  renderHomePage() {
    const videos = this.dataService.getVideos(); // Get all videos instead of filtered ones
    const categories = this.dataService.getCategories();
    
    return `
      <!-- Header and main navigation -->
      <header class="site-header">
        <div class="logo">PizzaDeck</div>
        <nav class="main-nav">
          <ul>
            <li><a href="#" class="nav-link">Explore</a></li>
            <li><a href="#" class="nav-link active">Home</a></li>
          </ul>
        </nav>
        <div class="auth-buttons">
          <a href="#" class="login-btn">Log in</a>
          <a href="#" class="signup-btn">Sign Up Free</a>
        </div>
      </header>

      <!-- Hero section with search -->
      <section class="hero">
        <div class="hero-content">
          <h1 class="hero-title">The library of film,&nbsp;one beautiful video at a time.</h1>
          <p class="hero-subtitle">
            PizzaDeck is the largest collection of fully searchable high‑definition movie
            videos in the world.
          </p>
          <form class="search-form" action="#" method="get">
            <input
              type="text"
              class="search-input"
              placeholder="Search by tag, mood, color, composition or movie…"
              aria-label="Search"
              value="${this.currentFilters.search}"
            />
            <button type="submit" class="search-button" aria-label="Search">
              <svg
                xmlns="http://www.w3.org/2000/svg"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                width="20"
                height="20"
              >
                <circle cx="11" cy="11" r="8"></circle>
                <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
              </svg>
            </button>
          </form>
        </div>
      </section>

      <!-- Category filters -->
      <section class="categories">
        <h2 class="section-title">Browse by Category</h2>
        <div class="category-list">
          <button class="category-item ${this.currentFilters.category === 'all' ? 'active' : ''}">Show All</button>
          ${categories.map(category => 
            `<button class="category-item ${category === this.currentFilters.category ? 'active' : ''}">${category}</button>`
          ).join('')}
        </div>
        <div class="video-count">
          <span>Showing ${videos.length} videos</span>
        </div>
      </section>

      <!-- Grid of cinematic tag videos -->
      <section class="tag-grid">
        ${this.renderVideoGrid(videos)}
      </section>

      <!-- Footer -->
      <footer class="site-footer">
        <p>&copy; 2025 PizzaDeck. All rights reserved.</p>
      </footer>
    `;
  }

  renderExplorePage() {
    const urlParams = new URLSearchParams(window.location.search);
    const searchParam = urlParams.get('search');
    
    // If there's a search parameter, update the current filters
    if (searchParam) {
      this.currentFilters.search = decodeURIComponent(searchParam);
    }
    
    // Only load videos for the current category if one is selected
    const videos = this.selectedPath ? 
      this.dataService.getVideosFromHierarchyPath(this.selectedPath) : 
      this.dataService.filterVideos(this.currentFilters);
    const allVideos = this.dataService.getVideos();
    
    return `
      <!-- Persistent header shared with other pages -->
      <header class="site-header">
        <div class="logo">PizzaDeck</div>
        <nav class="main-nav">
          <ul>
            <li><a href="#" class="nav-link active">Explore</a></li>
            <li><a href="#" class="nav-link">Home</a></li>
          </ul>
        </nav>
        <div class="auth-buttons">
          <a href="#" class="login-btn">Log in</a>
          <a href="#" class="signup-btn">Sign Up Free</a>
        </div>
      </header>

      <!-- Begin explore layout -->
      <div class="explore-wrapper">
        <!-- Sidebar navigation on the left -->
        <aside class="sidebar">
          <div class="sidebar-search">
            <input
              type="text"
              class="sidebar-search-input"
              placeholder="Add search term"
              aria-label="Search term"
              value="${searchParam ? decodeURIComponent(searchParam) : ''}"
            />
            <button class="sidebar-search-btn" aria-label="Add search term">
              <svg
                xmlns="http://www.w3.org/2000/svg"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                width="16"
                height="16"
              >
                <line x1="12" y1="5" x2="12" y2="19" />
                <line x1="5" y1="12" x2="19" y2="12" />
              </svg>
            </button>
          </div>
          ${this.renderDynamicSidebar()}
        </aside>

        <!-- Main content area on the right -->
        <main class="explore-main">
          <!-- Top bar with results count, view modes and sort options -->
          <div class="filter-top">
            <div class="view-modes">
              <button class="view-mode-btn active" aria-label="Grid view" data-view="grid">
                <!-- Grid icon (2x2) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <rect x="3" y="3" width="8" height="8" rx="1" />
                  <rect x="13" y="3" width="8" height="8" rx="1" />
                  <rect x="3" y="13" width="8" height="8" rx="1" />
                  <rect x="13" y="13" width="8" height="8" rx="1" />
                </svg>
              </button>
              <button class="view-mode-btn" aria-label="Rows view" data-view="rows">
                <!-- Rows icon (horizontal lines) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <rect x="3" y="5" width="18" height="2" rx="1" />
                  <rect x="3" y="11" width="18" height="2" rx="1" />
                  <rect x="3" y="17" width="18" height="2" rx="1" />
                </svg>
              </button>
              <button class="view-mode-btn" aria-label="List view" data-view="list">
                <!-- List icon (bulleted list) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <rect x="3" y="4" width="3" height="3" rx="1.5" />
                  <rect x="8" y="5" width="13" height="1" />
                  <rect x="3" y="10" width="3" height="3" rx="1.5" />
                  <rect x="8" y="11" width="13" height="1" />
                  <rect x="3" y="16" width="3" height="3" rx="1.5" />
                  <rect x="8" y="17" width="13" height="1" />
                </svg>
              </button>
              <button class="view-mode-btn" aria-label="Shuffle view" data-view="shuffle">
                <!-- Shuffle/random icon (cross arrows) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <path d="M4 4h5l2.5 4L10 12l-2.5 4H4" stroke="currentColor" stroke-width="2" fill="none" />
                  <path d="M20 4h-5l-2.5 4L14 12l2.5 4H20" stroke="currentColor" stroke-width="2" fill="none" />
                </svg>
              </button>
            </div>
            <div class="sort-by">
              <label for="sort-select">Sort by:</label>
              <select id="sort-select">
                <option value="random">Random</option>
                <option value="alphabetical">Alphabetical</option>
                <option value="popular">Most Popular</option>
              </select>
            </div>
          </div>
          
          <!-- Grid of tag videos -->
          <section class="tag-grid explore-grid">
            ${this.renderVideoGrid(videos)}
          </section>
        </main>
      </div>

      <!-- Footer -->
      <footer class="site-footer">
        <p>&copy; 2025 PizzaDeck. All rights reserved.</p>
      </footer>
    `;
  }

  renderDynamicSidebar() {
    const hierarchy = this.dataService.getSidebarHierarchy();
    
    if (!hierarchy || hierarchy.length === 0) {
      return '<div class="sidebar-section"><p>No content available</p></div>';
    }
    
    return hierarchy.map(category => {
      return this.renderSidebarItem(category);
    }).join('');
  }

  renderSidebarItem(item, level = 0) {
    const hasChildren = item.children && item.children.length > 0;
    const hasVideos = item.videos && item.videos.length > 0;
    
    if (!hasChildren && !hasVideos) {
      return '';
    }

    const indentClass = level > 0 ? 'sidebar-item-nested' : '';
    
    if (hasChildren) {
      // This is an expandable item
      return `
        <div class="sidebar-section ${indentClass}">
          <button class="sidebar-heading" type="button">
            <span>${item.name}</span>
            <svg class="collapse-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="3 4 6 7 9 4" />
            </svg>
          </button>
          <div class="sidebar-submenu">
            ${item.children.map(child => this.renderSidebarItem(child, level + 1)).join('')}
          </div>
        </div>
      `;
    } else {
      // This is a clickable item with videos
      return `
        <div class="sidebar-item ${indentClass}" data-path="${item.path}">
          <a href="#" class="sidebar-link">${item.name}</a>
        </div>
      `;
    }
  }

  renderVideoGrid(videos) {
    if (videos.length === 0) {
      return `
        <div class="no-results">
          <h3>No videos found</h3>
          <p>Try adjusting your search or filter criteria.</p>
        </div>
      `;
    }

    return videos.map(video => `
      <article class="tag-item" data-video-id="${video.id}">
        ${video.isImage ? 
          `<img src="${video.videoSrc}" alt="${video.title}" loading="lazy" onerror="this.style.display='none'" onload="this.style.opacity='1'" style="opacity: 0; transition: opacity 0.3s ease;" />` :
          `<video autoplay muted loop playsinline loading="lazy" onloadeddata="this.style.opacity='1'" style="opacity: 0; transition: opacity 0.3s ease;">
            <source src="${video.webmSrc}" type="video/webm" />
            <source src="${video.videoSrc}" type="video/mp4" />
            <img src="${video.videoSrc}" alt="${video.title}" onerror="this.style.display='none'" />
          </video>`
        }
        <div class="tag-overlay">${video.title}</div>
      </article>
    `).join('');
  }

  renderCategoryPage() {
    const categoryVideos = this.dataService.getVideosFromCategory(this.currentCategory);
    const categoryName = this.getCategoryDisplayName(this.currentCategory);
    
    return `
      <!-- Persistent header shared with other pages -->
      <header class="site-header">
        <div class="logo">PizzaDeck</div>
        <nav class="main-nav">
          <ul>
            <li><a href="#" class="nav-link">Explore</a></li>
            <li><a href="#" class="nav-link active">Home</a></li>
          </ul>
        </nav>
        <div class="auth-buttons">
          <a href="#" class="login-btn">Log in</a>
          <a href="#" class="signup-btn">Sign Up Free</a>
        </div>
      </header>

      <!-- Begin category layout -->
      <div class="explore-wrapper">
        <!-- Sidebar navigation on the left -->
        <aside class="sidebar">
          <div class="sidebar-search">
            <input
              type="text"
              class="sidebar-search-input"
              placeholder="Add search term"
              aria-label="Search term"
            />
            <button class="sidebar-search-btn" aria-label="Add search term">
              <svg
                xmlns="http://www.w3.org/2000/svg"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                width="16"
                height="16"
              >
                <line x1="12" y1="5" x2="12" y2="19" />
                <line x1="5" y1="12" x2="19" y2="12" />
              </svg>
            </button>
          </div>
          ${this.renderDynamicSidebar()}
        </aside>

        <!-- Main content area on the right -->
        <main class="explore-main">
          <!-- Top bar with results count, view modes and sort options -->
          <div class="filter-top">
            <div class="view-modes">
              <button class="view-mode-btn active" aria-label="Grid view" data-view="grid">
                <!-- Grid icon (2x2) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <rect x="3" y="3" width="8" height="8" rx="1" />
                  <rect x="13" y="3" width="8" height="8" rx="1" />
                  <rect x="3" y="13" width="8" height="8" rx="1" />
                  <rect x="13" y="13" width="8" height="8" rx="1" />
                </svg>
              </button>
              <button class="view-mode-btn" aria-label="Rows view" data-view="rows">
                <!-- Rows icon (horizontal lines) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <rect x="3" y="5" width="18" height="2" rx="1" />
                  <rect x="3" y="11" width="18" height="2" rx="1" />
                  <rect x="3" y="17" width="18" height="2" rx="1" />
                </svg>
              </button>
              <button class="view-mode-btn" aria-label="List view" data-view="list">
                <!-- List icon (bulleted list) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <rect x="3" y="4" width="3" height="3" rx="1.5" />
                  <rect x="8" y="5" width="13" height="1" />
                  <rect x="3" y="10" width="3" height="3" rx="1.5" />
                  <rect x="8" y="11" width="13" height="1" />
                  <rect x="3" y="16" width="3" height="3" rx="1.5" />
                  <rect x="8" y="17" width="13" height="1" />
                </svg>
              </button>
              <button class="view-mode-btn" aria-label="Shuffle view" data-view="shuffle">
                <!-- Shuffle/random icon (cross arrows) -->
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                >
                  <path d="M4 4h5l2.5 4L10 12l-2.5 4H4" stroke="currentColor" stroke-width="2" fill="none" />
                  <path d="M20 4h-5l-2.5 4L14 12l2.5 4H20" stroke="currentColor" stroke-width="2" fill="none" />
                </svg>
              </button>
            </div>
            <div class="sort-by">
              <label for="sort-select">Sort by:</label>
              <select id="sort-select">
                <option value="random">Random</option>
                <option value="alphabetical">Alphabetical</option>
                <option value="popular">Most Popular</option>
              </select>
            </div>
          </div>
          
          <!-- Grid of tag videos with loading state -->
          <section class="tag-grid explore-grid">
            ${categoryVideos.length > 0 ? this.renderVideoGrid(categoryVideos) : this.renderLoadingSkeleton(categoryVideos.length)}
          </section>
        </main>
      </div>

      <!-- Footer -->
      <footer class="site-footer">
        <p>&copy; 2025 PizzaDeck. All rights reserved.</p>
      </footer>
    `;
  }

  renderLoadingSkeleton(count = 6) {
    return Array(count).fill(0).map((_, i) => `
      <article class="tag-item skeleton">
        <div class="skeleton-image"></div>
        <div class="skeleton-overlay"></div>
      </article>
    `).join('');
  }

  getCategoryDisplayName(categoryPath) {
    const categoryMap = {
      'front_light': 'Front Light',
      'right_side_light': 'Right Side Light',
      'mixed_light_direction': 'Mixed Light Direction',
      'ambient_light': 'Ambient Light'
    };
    return categoryMap[categoryPath] || categoryPath;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new PizzaDeckApp();
}); 