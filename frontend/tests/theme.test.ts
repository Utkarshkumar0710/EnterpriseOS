import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ThemeToggle } from "@/components/ThemeToggle";
import {
  applyThemeToDocument,
  getInitialTheme,
  THEME_STORAGE_KEY,
  toggleThemeValue,
} from "@/lib/theme";

describe("Theme utilities and ThemeToggle", () => {
  it("defaults to dark theme when storage is empty or invalid", () => {
    expect(getInitialTheme(undefined)).toBe("dark");
    expect(getInitialTheme({ getItem: () => null })).toBe("dark");
    expect(getInitialTheme({ getItem: () => "invalid" })).toBe("dark");
  });

  it("reads persisted theme from storage", () => {
    const storage = {
      getItem: (key: string) => (key === THEME_STORAGE_KEY ? "light" : null),
    };
    expect(getInitialTheme(storage)).toBe("light");
  });

  it("toggles between dark and light", () => {
    expect(toggleThemeValue("dark")).toBe("light");
    expect(toggleThemeValue("light")).toBe("dark");
  });

  it("applies and removes the dark class on the root element", () => {
    const classes = new Set<string>();
    const fakeRoot = {
      classList: {
        add: (c: string) => classes.add(c),
        remove: (c: string) => classes.delete(c),
      },
    } as unknown as HTMLElement;

    applyThemeToDocument("dark", fakeRoot);
    expect(classes.has("dark")).toBe(true);

    applyThemeToDocument("light", fakeRoot);
    expect(classes.has("dark")).toBe(false);
  });

  it("renders accessible toggle labels for both themes", () => {
    const darkHtml = renderToStaticMarkup(
      createElement(ThemeToggle, { theme: "dark", onToggle: () => {} }),
    );
    expect(darkHtml).toContain("Switch to light theme");

    const lightHtml = renderToStaticMarkup(
      createElement(ThemeToggle, { theme: "light", onToggle: () => {} }),
    );
    expect(lightHtml).toContain("Switch to dark theme");
  });
});
