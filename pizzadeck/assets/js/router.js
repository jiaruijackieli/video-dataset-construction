/**
 * Simple Router for PizzaDeck
 * Handles client-side navigation and URL management
 */

class Router {
  constructor() {
    this.routes = new Map();
    this.currentRoute = null;
    this.init();
  }

  init() {
    window.addEventListener('popstate', (e) => {
      this.handleRoute(window.location.pathname);
    });

    // Handle initial route - check if we're on explore.html
    const currentPath = window.location.pathname;
    const currentUrl = window.location.href;
    
    console.log('Router init - currentPath:', currentPath, 'currentUrl:', currentUrl);
    
    if (currentPath.includes('explore.html') || currentUrl.includes('explore.html')) {
      console.log('Router detected explore page, handling route /explore');
      this.handleRoute('/explore');
    } else {
      console.log('Router handling route:', currentPath);
      this.handleRoute(currentPath);
    }
  }

  addRoute(path, handler) {
    this.routes.set(path, handler);
  }

  navigate(path) {
    window.history.pushState({}, '', path);
    this.handleRoute(path);
  }

  handleRoute(path) {
    // Extract just the pathname part (before query parameters)
    const pathname = path.split('?')[0];
    
    // Clean up path
    const cleanPath = pathname === '/' ? '/home' : pathname;
    const route = cleanPath.replace('.html', '');
    
    console.log('Router handling route:', route, 'from path:', path);
    
    const handler = this.routes.get(route) || this.routes.get('/home');
    
    if (handler) {
      this.currentRoute = route;
      handler();
    }
  }

  getCurrentRoute() {
    return this.currentRoute;
  }
}

// Export for use in other modules
window.Router = Router; 