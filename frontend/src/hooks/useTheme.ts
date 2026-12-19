import { useCallback, useEffect, useState } from "react";
import {
  applyThemeToDocument,
  getInitialTheme,
  THEME_STORAGE_KEY,
  toggleThemeValue,
} from "@/lib/theme";
import type { ThemeMode } from "@/types/operations";

export function useTheme() {
  const [theme, setTheme] = useState<ThemeMode>(() =>
    getInitialTheme(
      typeof window !== "undefined" ? window.localStorage : undefined,
    ),
  );

  useEffect(() => {
    applyThemeToDocument(theme, document.documentElement);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage write errors
    }
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => toggleThemeValue(prev));
  }, []);

  return { theme, setTheme, toggleTheme };
}
