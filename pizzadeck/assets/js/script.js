/**
 * Custom client-side behaviour for PizzaDeck.
 * This file contains additional functionality beyond the main app.js
 */

function initPizzaDeck() {
  // Handle category button highlighting (for potential future filtering)
  const categoryButtons = document.querySelectorAll('.category-item');
  categoryButtons.forEach(btn => {
    btn.addEventListener('click', () => {
      categoryButtons.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
    });
  });

  // Sidebar collapsible sections for explore page
  // Collapsible sidebar headings (supports nested sections) for explore page
  const sidebarHeadings = document.querySelectorAll('.sidebar-heading');
  sidebarHeadings.forEach(heading => {
    heading.addEventListener('click', () => {
      const section = heading.closest('.sidebar-section');
      if (!section) return;
      const submenu = section.querySelector(':scope > .sidebar-submenu');
      const isExpanded = section.classList.contains('expanded');
      if (submenu) {
        if (isExpanded) {
          // Collapse: transition from current height to 0
          submenu.style.maxHeight = submenu.scrollHeight + 'px';
          // Force reflow
          void submenu.offsetHeight;
          // Collapse to zero height
          submenu.style.maxHeight = '0px';
          section.classList.remove('expanded');
        } else {
          section.classList.add('expanded');
          // Expand: start at 0 (if previously collapsed) and animate to full height
          // Measure natural height
          const fullHeight = submenu.scrollHeight;
          submenu.style.maxHeight = fullHeight + 'px';
          // After transition ends, remove max-height so that future content changes (e.g. expanding nested sections) adjust automatically
          const onTransitionEnd = (e) => {
            if (e.target === submenu) {
              submenu.style.maxHeight = 'none';
              submenu.removeEventListener('transitionend', onTransitionEnd);
            }
          };
          submenu.addEventListener('transitionend', onTransitionEnd);
        }
      } else {
        // If no submenu, just toggle expanded state on the section for arrow colour change
        section.classList.toggle('expanded');
      }
    });
  });

  // View mode buttons functionality for explore page
  const viewModeButtons = document.querySelectorAll('.view-mode-btn');
  const tagGrid = document.querySelector('.tag-grid');
  if (viewModeButtons.length && tagGrid) {
    viewModeButtons.forEach(btn => {
      btn.addEventListener('click', () => {
        const mode = btn.dataset.view;
        viewModeButtons.forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        tagGrid.classList.remove('rows-view', 'list-view');
        if (mode === 'rows') {
          tagGrid.classList.add('rows-view');
        } else if (mode === 'list') {
          tagGrid.classList.add('list-view');
        }
        // Shuffle items when shuffle mode is selected
        if (mode === 'shuffle') {
          const items = Array.from(tagGrid.children);
          for (let i = items.length - 1; i > 0; i--) {
            const j = Math.floor(Math.random() * (i + 1));
            [items[i], items[j]] = [items[j], items[i]];
          }
          items.forEach(item => tagGrid.appendChild(item));
        }
      });
    });
  }
}

// Initialise immediately if DOM is already loaded; otherwise wait for DOMContentLoaded
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initPizzaDeck);
} else {
  initPizzaDeck();
}