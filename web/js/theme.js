// Theme: OS preference by default, manual override persisted (UI-2).
const KEY = "sb-theme";

export function currentTheme() {
  return document.documentElement.getAttribute("data-theme") || "dark";
}

export function setTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  try {
    localStorage.setItem(KEY, theme);
  } catch (e) {}
  window.dispatchEvent(new CustomEvent("themechange", { detail: theme }));
}

export function toggleTheme() {
  setTheme(currentTheme() === "dark" ? "light" : "dark");
}

export function hasManualPreference() {
  try {
    return !!localStorage.getItem(KEY);
  } catch (e) {
    return false;
  }
}

// follow OS changes until the user picks manually
matchMedia("(prefers-color-scheme: light)").addEventListener("change", (e) => {
  if (!hasManualPreference()) {
    document.documentElement.setAttribute("data-theme", e.matches ? "light" : "dark");
  }
});
