(function () {
  const root = document.documentElement;
  const button = document.getElementById("theme-toggle");
  const favicon = document.getElementById("favicon");

  function applyTheme(theme) {
    root.setAttribute("data-theme", theme);

    if (favicon) {
      favicon.href = theme === "light" ? favicon.dataset.light : favicon.dataset.dark;
    }
  }

  const savedTheme = localStorage.getItem("homecams-theme");
  applyTheme(savedTheme === "light" || savedTheme === "dark" ? savedTheme : "dark");

  if (button) {
    button.addEventListener("click", () => {
      const current = root.getAttribute("data-theme") || "dark";
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next);
      localStorage.setItem("homecams-theme", next);
    });
  }

  function scrollStorageKey(url) {
    return `homecams-scroll:${url.pathname}${url.search}`;
  }

  function getPageType(pathname) {
    if (pathname === "/") return "dashboard";
    if (pathname.startsWith("/day/")) return "day";
    if (pathname.startsWith("/clip/")) return "clip";
    return "other";
  }

  function shouldPreserveScroll(currentUrl, targetUrl) {
    const currentType = getPageType(currentUrl.pathname);
    const targetType = getPageType(targetUrl.pathname);

    return currentType === targetType;
  }

  function restoreScroll() {
    const key = scrollStorageKey(window.location);
    const saved = sessionStorage.getItem(key);

    if (saved === null) {
      return;
    }

    const y = parseInt(saved, 10);
    if (Number.isNaN(y)) {
      sessionStorage.removeItem(key);
      return;
    }

    requestAnimationFrame(() => {
      window.scrollTo(0, y);
      setTimeout(() => {
        window.scrollTo(0, y);
      }, 50);
    });

    sessionStorage.removeItem(key);
  }

  function setupPreserveScrollLinks() {
    const selectors = [
      ".pagination a",
      ".nav-row a",
      ".nav-back",
      ".chip-row a",
      ".list-item"
    ];

    document.querySelectorAll(selectors.join(", ")).forEach((link) => {
      link.addEventListener("click", () => {
        const current = new URL(window.location.href);
        const target = new URL(link.href, window.location.origin);

        if (!shouldPreserveScroll(current, target)) {
          return;
        }

        const targetKey = scrollStorageKey(target);
        sessionStorage.setItem(targetKey, String(window.scrollY));
      });
    });
  }

  restoreScroll();
  setupPreserveScrollLinks();
})();