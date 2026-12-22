import { AlertTriangle, FolderOpen, Loader2, RefreshCw } from 'lucide-react';

export function LoadingState({ title = 'Loading...', subtitle = 'Preparing your workspace.' }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="app-card flex flex-col items-center justify-center p-10 text-center"
    >
      <Loader2 size={28} strokeWidth={1.75} className="animate-spin text-[var(--accent)]" />
      <p className="mt-3 text-base font-semibold text-[var(--text)]">{title}</p>
      <p className="mt-1 text-sm text-[var(--text-muted)]">{subtitle}</p>
    </div>
  );
}

export function ErrorBanner({
  title = 'Something went wrong',
  message,
  onRetry,
  onDismiss,
}) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="app-card flex flex-col gap-3 border-l-4 border-l-[var(--error)] p-4 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-[var(--error)]" />
        <div>
          <p className="text-sm font-semibold text-[var(--text)]">{title}</p>
          <p className="mt-0.5 text-sm text-[var(--error)]">{message}</p>
        </div>
      </div>
      <div className="flex items-center gap-2 self-end sm:self-center">
        {onRetry && (
          <button type="button" onClick={onRetry} className="btn-danger px-3 py-1.5 text-xs">
            <RefreshCw size={14} strokeWidth={1.75} />
            Retry
          </button>
        )}
        {onDismiss && (
          <button type="button" onClick={onDismiss} className="btn-secondary px-3 py-1.5 text-xs">
            Dismiss
          </button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({
  icon: Icon = FolderOpen,
  title = 'Nothing here yet',
  description = 'Get started by creating your first item.',
  action,
}) {
  return (
    <div className="app-card flex flex-col items-center justify-center p-10 text-center">
      <Icon size={28} strokeWidth={1.75} className="text-[var(--accent)]" />
      <h3 className="mt-3 text-base font-semibold text-[var(--text)]">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[var(--text-muted)]">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
