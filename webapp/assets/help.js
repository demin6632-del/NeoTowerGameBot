(() => {
  "use strict";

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

  openButton.addEventListener("click", open);
  closeButton.addEventListener("click", close);
  modal.addEventListener("click", (event) => {
    if (event.target === modal) close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !modal.classList.contains("hidden")) close();
  });
})();
