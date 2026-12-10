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

  const openButton = document.getElementById("optional-help-open");
  const modal = document.getElementById("optional-help");
  const closeButton = document.getElementById("optional-help-close");
  if (!openButton || !modal || !closeButton) return;

  const open = () => {
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    closeButton.focus();
  };
  const close = () => {
    modal.classList.add("hidden");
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
