import { MoonIcon, SunIcon } from "@/components/icons";
import type { ThemeMode } from "@/types/operations";

export function ThemeToggle({
  theme,
  onToggle,
}: {
  theme: ThemeMode;
  onToggle: () => void;
}) {
  const isDark = theme === "dark";
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={`Switch to ${isDark ? "light" : "dark"} theme`}
      title={`Switch to ${isDark ? "light" : "dark"} theme`}
      className="inline-flex h-9 items-center gap-2 rounded-lg border border-borderSubtle bg-surface px-2.5 text-xs font-medium text-inkMuted transition-colors hover:border-borderStrong hover:text-ink"
    >
      {isDark ? (
        <SunIcon className="h-4 w-4 text-emerald-400" />
      ) : (
        <MoonIcon className="h-4 w-4 text-teal-600" />
      )}
      <span className="hidden sm:inline">{isDark ? "Dark" : "Light"}</span>
    </button>
  );
}
