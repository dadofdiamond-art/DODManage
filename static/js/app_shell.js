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

  // Global Roaring Panther Waiting Loader
  const loaderOverlay = document.getElementById("pantherLoaderOverlay");
  const loaderTextEl = document.getElementById("pantherLoaderText");
  let activeLoaderCount = 0;

  function showPantherLoader(message) {
    if (!loaderOverlay) return;
    activeLoaderCount += 1;
    if (loaderTextEl && message) {
      loaderTextEl.textContent = message;
    } else if (loaderTextEl && activeLoaderCount === 1) {
      loaderTextEl.textContent = "Processing...";
    }
    loaderOverlay.classList.add("active");
    loaderOverlay.setAttribute("aria-hidden", "false");
  }

  function hidePantherLoader(force) {
    if (!loaderOverlay) return;
    activeLoaderCount = force ? 0 : Math.max(0, activeLoaderCount - 1);
    if (activeLoaderCount === 0) {
      loaderOverlay.classList.remove("active");
      loaderOverlay.setAttribute("aria-hidden", "true");
    }
  }

  window.showPantherLoader = showPantherLoader;
  window.hidePantherLoader = hidePantherLoader;

  if (typeof window.fetch === "function" && loaderOverlay) {
    const nativeFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      const url = typeof input === "string" ? input : (input && input.url) || "";
      const isSilent = (init && init.silentLoader) || url.includes("/api/check-order-id/");
      if (isSilent) {
        return nativeFetch(input, init);
      }
      showPantherLoader();
      return nativeFetch(input, init).finally(() => {
        hidePantherLoader();
      });
    };
  }

  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (
      form &&
      !e.defaultPrevented &&
      !form.hasAttribute("data-no-loader") &&
      form.getAttribute("target") !== "_blank"
    ) {
      showPantherLoader("Please wait...");
    }
  });

  document.addEventListener("click", (e) => {
    const link = e.target && e.target.closest ? e.target.closest("a.sidebar-link") : null;
    if (
      link &&
      link.href &&
      !link.hasAttribute("download") &&
      link.getAttribute("target") !== "_blank" &&
      !link.getAttribute("href").startsWith("#")
    ) {
      showPantherLoader("Loading...");
    }
  });

  window.addEventListener("pageshow", () => {
    hidePantherLoader(true);
  });
})();
