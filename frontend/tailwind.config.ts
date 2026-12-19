import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      colors: {
        canvas: "rgb(var(--eos-canvas) / <alpha-value>)",
        sidebar: "rgb(var(--eos-sidebar) / <alpha-value>)",
        surface: "rgb(var(--eos-surface) / <alpha-value>)",
        elevated: "rgb(var(--eos-elevated) / <alpha-value>)",
        popover: "rgb(var(--eos-popover) / <alpha-value>)",
        borderSubtle: "rgb(var(--eos-border-subtle) / <alpha-value>)",
        borderStrong: "rgb(var(--eos-border-strong) / <alpha-value>)",
        ink: "rgb(var(--eos-text-primary) / <alpha-value>)",
        inkMuted: "rgb(var(--eos-text-secondary) / <alpha-value>)",
        inkSubtle: "rgb(var(--eos-text-muted) / <alpha-value>)",
        primary: "rgb(var(--eos-primary) / <alpha-value>)",
        success: "rgb(var(--eos-success) / <alpha-value>)",
        warning: "rgb(var(--eos-warning) / <alpha-value>)",
        danger: "rgb(var(--eos-danger) / <alpha-value>)",
        accent: {
          DEFAULT: "rgb(var(--eos-accent) / <alpha-value>)",
          teal: "rgb(var(--eos-accent-teal) / <alpha-value>)",
        },
      },
      boxShadow: {
        card: "var(--eos-shadow-card)",
        popover: "var(--eos-shadow-popover)",
        glow: "var(--eos-shadow-glow)",
      },
    },
  },
  plugins: [],
};

export default config;
