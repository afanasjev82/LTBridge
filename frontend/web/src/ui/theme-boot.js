// Sets the theme before the first paint. The build puts this text into the head of index.html.
(() => {
  let theme = null;
  try {
    theme = localStorage.getItem("ltbridge.theme");
  } catch {
    // No store in this browser: the theme of the system.
  }
  if (theme !== "light" && theme !== "dark") {
    theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  document.documentElement.dataset.theme = theme;
})();
