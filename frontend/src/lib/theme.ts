import type { ThemeMode } from "@/types/operations";

export const THEME_STORAGE_KEY = "enterpriseos-theme";

export function getInitialTheme(storage?: Pick<Storage, "getItem">): ThemeMode {
  try {
    const saved = storage?.getItem(THEME_STORAGE_KEY);
    if (saved === "dark" || saved === "light") {
      return saved;
    }
  } catch {
    // Ignore storage access errors in restricted environments
  }
  return "dark";
}

export function toggleThemeValue(current: ThemeMode): ThemeMode {
  return current === "dark" ? "light" : "dark";
}

export function applyThemeToDocument(
  theme: ThemeMode,
  root?: HTMLElement | null,
): void {
  if (!root) {
    return;
  }
  if (theme === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
}
