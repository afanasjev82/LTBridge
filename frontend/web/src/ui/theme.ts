// The theme after the start. `theme-boot.js` sets the first one.
export type Theme = "light" | "dark";

const KEY = "ltbridge.theme";
/** The user chose on this visit. The browser can refuse to keep the choice. */
let chosen = false;

export const themeNow = (): Theme =>
  document.documentElement.dataset.theme === "dark" ? "dark" : "light";

function show(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

export function chooseTheme(theme: Theme): void {
  show(theme);
  chosen = true;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // The choice is then for this visit only.
  }
}

function isChosen(): boolean {
  if (chosen) return true;
  try {
    const stored = localStorage.getItem(KEY);
    return stored === "light" || stored === "dark";
  } catch {
    return false;
  }
}

/** Without a choice of the user the page goes with the system. Returns the function to stop. */
export function followSystem(onChange: (theme: Theme) => void): () => void {
  const system = matchMedia("(prefers-color-scheme: dark)");
  const follow = () => {
    if (isChosen()) return;
    show(system.matches ? "dark" : "light");
    onChange(themeNow());
  };
  system.addEventListener("change", follow);
  return () => system.removeEventListener("change", follow);
}
