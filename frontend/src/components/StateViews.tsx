export function EmptyState({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="rounded-lg border border-dashed border-borderStrong bg-elevated/60 p-8 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      <p className="mt-1 text-xs text-inkMuted">{description}</p>
    </div>
  );
}

export function LoadingState({ label = "Loading..." }: { label?: string }) {
  return (
    <div
      className="space-y-3 rounded-lg border border-borderSubtle bg-surface p-6"
      role="status"
      aria-live="polite"
    >
      <div className="h-4 w-1/3 animate-pulse rounded bg-elevated" />
      <div className="h-3 w-2/3 animate-pulse rounded bg-elevated" />
      <p className="text-xs text-inkSubtle">{label}</p>
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      className="rounded-lg border border-rose-600/25 bg-rose-500/10 p-4 text-sm text-rose-700 dark:border-rose-400/25 dark:text-rose-300"
      role="alert"
    >
      <p className="font-semibold">{title}</p>
      <p className="mt-1 text-xs opacity-90">{message}</p>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 rounded-md border border-rose-600/30 bg-surface px-3 py-1 text-xs font-medium text-ink hover:bg-elevated"
        >
          Retry
        </button>
      ) : null}
    </div>
  );
}
