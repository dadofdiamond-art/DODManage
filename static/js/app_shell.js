(function () {
  "use strict";

  const STORAGE_KEY = "dod_sidebar_hidden";
  const toggleBtn = document.getElementById("sidebarToggleBtn");
  const closeBtn = document.getElementById("sidebarCloseBtn");
  const backdrop = document.getElementById("sidebarBackdrop");
  const mediaQuery = window.matchMedia("(max-width: 960px)");

  function syncAria() {
    if (!toggleBtn) return;
    const isMobile = mediaQuery.matches;
    const expanded = isMobile
      ? document.body.classList.contains("sidebar-open")
      : !document.body.classList.contains("sidebar-collapsed");
    toggleBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
  }

  function applyDesktopPreference() {
    if (mediaQuery.matches) {
      document.body.classList.remove("sidebar-collapsed");
    } else {
      document.body.classList.remove("sidebar-open");
      if (window.localStorage.getItem(STORAGE_KEY) === "1") {
        document.body.classList.add("sidebar-collapsed");
      } else {
        document.body.classList.remove("sidebar-collapsed");
      }
    }
    syncAria();
  }

  function toggleSidebar() {
    if (mediaQuery.matches) {
      document.body.classList.toggle("sidebar-open");
    } else {
      const collapsed = document.body.classList.toggle("sidebar-collapsed");
      try {
        window.localStorage.setItem(STORAGE_KEY, collapsed ? "1" : "0");
      } catch (_err) {
        // Ignore storage quota errors
      }
    }
    syncAria();
  }

  function closeMobileSidebar() {
    if (document.body.classList.contains("sidebar-open")) {
      document.body.classList.remove("sidebar-open");
      syncAria();
    }
  }

  if (toggleBtn) {
    toggleBtn.addEventListener("click", toggleSidebar);
  }
  if (closeBtn) {
    closeBtn.addEventListener("click", closeMobileSidebar);
  }
  if (backdrop) {
    backdrop.addEventListener("click", closeMobileSidebar);
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeMobileSidebar();
    }
  });
  if (mediaQuery.addEventListener) {
    mediaQuery.addEventListener("change", applyDesktopPreference);
  }
  applyDesktopPreference();

  // Disable mouse-wheel scrolling / accidental value changes on every number input
  document.addEventListener(
    "wheel",
    (e) => {
      const target = e.target;
      if (target && target.tagName === "INPUT" && target.type === "number") {
        e.preventDefault();
        target.blur();
      } else if (
        document.activeElement &&
        document.activeElement.tagName === "INPUT" &&
        document.activeElement.type === "number"
      ) {
        document.activeElement.blur();
      }
    },
    { passive: false }
  );
})();
