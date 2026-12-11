(() => {
  "use strict";

  // Keep the final content clear of the fixed in-app navigation and Telegram's
  // own bottom safe area, including on devices with a gesture/navigation bar.
  const layoutFix = document.createElement("style");
  layoutFix.textContent = `
    html, body {
      min-height: 100%;
      scroll-padding-bottom: calc(180px + env(safe-area-inset-bottom, 0px));
    }
    body {
      min-height: 100dvh;
    }
    .app-shell {
      min-height: 100dvh;
      padding-bottom: calc(
        176px +
        max(
          env(safe-area-inset-bottom, 0px),
          var(--tg-content-safe-area-inset-bottom, 0px),
          var(--tg-safe-area-inset-bottom, 0px)
        )
      );
    }
    #game, #section-content {
      scroll-margin-bottom: 176px;
    }
    .bottom-nav {
      bottom: max(
        8px,
        env(safe-area-inset-bottom, 0px),
        var(--tg-safe-area-inset-bottom, 0px)
      );
    }
    .optional-help-panel {
      padding-bottom: max(24px, env(safe-area-inset-bottom, 0px));
    }
  `;
  document.head.appendChild(layoutFix);

  // The guide is a true modal: it must sit above the fixed game navigation.
  // Keep the panel inside the phone viewport and make its own content scrollable.
  const guideModalFix = document.createElement("style");
  guideModalFix.textContent = `
    #optional-help.optional-help-backdrop {
      position: fixed !important;
      inset: 0 !important;
      z-index: 10000 !important;
      display: grid;
      place-items: center;
      box-sizing: border-box;
      padding: max(10px, env(safe-area-inset-top, 0px))
        10px
        max(10px, env(safe-area-inset-bottom, 0px));
      overflow: hidden;
    }
    #optional-help.optional-help-backdrop.hidden { display: none !important; }
    #optional-help .optional-help-panel {
      position: relative;
      z-index: 10001;
      box-sizing: border-box !important;
      width: min(100%, 560px) !important;
      min-width: 0 !important;
      max-width: 100% !important;
      max-height: calc(100dvh - max(20px, env(safe-area-inset-top, 0px)) - max(20px, env(safe-area-inset-bottom, 0px))) !important;
      margin: 0 auto;
      padding: 18px 16px max(28px, env(safe-area-inset-bottom, 0px)) !important;
      overflow-x: hidden !important;
      overflow-y: auto !important;
      overscroll-behavior: contain;
      -webkit-overflow-scrolling: touch;
      overflow-wrap: anywhere;
    }
    #optional-help .optional-help-panel *,
    #optional-help .optional-help-panel *::before,
    #optional-help .optional-help-panel *::after {
      box-sizing: border-box;
      max-width: 100%;
    }
    #optional-help .optional-help-panel p,
    #optional-help .optional-help-panel li {
      min-width: 0;
      overflow-wrap: anywhere;
      word-break: normal;
    }
    #optional-help .optional-help-head {
      position: sticky;
      top: -18px;
      z-index: 2;
      flex: 0 0 auto;
    }
    #navigation.bottom-nav { z-index: 100 !important; }
  `;
  document.head.appendChild(guideModalFix);


  const openButton = document.getElementById("optional-help-open");
  const modal = document.getElementById("optional-help");
  const closeButton = document.getElementById("optional-help-close");
  if (!openButton || !modal || !closeButton) return;

  const open = () => {
    modal.classList.remove("hidden");
    document.body.classList.add("guide-open");
    modal.setAttribute("aria-hidden", "false");
    const panel = modal.querySelector(".optional-help-panel");
    if (panel) panel.scrollTop = 0;
    closeButton.focus();
  };
  const close = () => {
    modal.classList.add("hidden");
    document.body.classList.remove("guide-open");
    modal.setAttribute("aria-hidden", "true");
    openButton.focus();
  };


  const toc = modal.querySelector(".optional-help-toc");
  if (toc) {
    toc.addEventListener("click", (event) => {
      const link = event.target.closest("a[href^='#help-']");
      if (!link) return;
      const target = modal.querySelector(link.getAttribute("href"));
      if (!target) return;
      event.preventDefault();
      const top = target.getBoundingClientRect().top -
        modal.querySelector(".optional-help-panel").getBoundingClientRect().top +
        modal.querySelector(".optional-help-panel").scrollTop - 12;
      modal.querySelector(".optional-help-panel").scrollTo({ top, behavior: "smooth" });
      target.focus({ preventScroll: true });
    });
  }

  openButton.addEventListener("click", open);
  closeButton.addEventListener("click", close);
  modal.addEventListener("click", (event) => {
    if (event.target === modal) close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !modal.classList.contains("hidden")) close();
  });
})();
