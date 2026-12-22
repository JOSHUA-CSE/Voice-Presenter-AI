const STATUS_STYLES = {
  DRAFT: 'bg-[var(--surface-muted)] text-[var(--text-muted)]',
  UNDER_REVIEW: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  APPROVED: 'bg-[var(--success-soft)] text-[var(--success)]',
  CHANGES_REQUESTED: 'bg-[var(--warning-soft)] text-[var(--warning)]',
  ARCHIVED: 'bg-[var(--surface-muted)] text-[var(--text-muted)]',
  QUEUED: 'bg-[var(--warning-soft)] text-[var(--warning)]',
  VALIDATING: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  RESEARCHING: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  DRAFTING: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  AWAITING_USER_REVIEW: 'bg-[var(--warning-soft)] text-[var(--warning)]',
  GENERATING_VOICE: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  RENDERING_PPT: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  RENDERING_VIDEO: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  VALIDATING_OUTPUT: 'bg-[var(--success-soft)] text-[var(--success)]',
  COMPLETED: 'bg-[var(--success-soft)] text-[var(--success)]',
  FAILED: 'bg-[var(--error-soft)] text-[var(--error)]',
  CANCELLED: 'bg-[var(--surface-muted)] text-[var(--text-muted)]',
  NOT_CLONED: 'bg-[var(--surface-muted)] text-[var(--text-muted)]',
  CLONING: 'bg-[var(--accent-soft)] text-[var(--accent)]',
  READY: 'bg-[var(--success-soft)] text-[var(--success)]',
  DELETED: 'bg-[var(--surface-muted)] text-[var(--text-muted)]',
  PENDING: 'bg-[var(--surface-muted)] text-[var(--text-muted)]',
  GENERATING: 'bg-[var(--accent-soft)] text-[var(--accent)]',
};

const STATUS_LABELS = {
  DRAFT: 'Draft',
  UNDER_REVIEW: 'Under Review',
  APPROVED: 'Approved',
  CHANGES_REQUESTED: 'Changes Requested',
  ARCHIVED: 'Archived Snapshot',
  QUEUED: 'Queued',
  VALIDATING: 'Validating',
  RESEARCHING: 'Researching',
  DRAFTING: 'Drafting Script',
  AWAITING_USER_REVIEW: 'Awaiting Review',
  GENERATING_VOICE: 'Generating Voice',
  RENDERING_PPT: 'Rendering PPTX',
  RENDERING_VIDEO: 'Rendering Video',
  VALIDATING_OUTPUT: 'Validating Output',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
  NOT_CLONED: 'Not Cloned',
  CLONING: 'Cloning Voice',
  READY: 'Ready',
  DELETED: 'Provider Deleted',
  PENDING: 'Pending Audio',
  GENERATING: 'Generating Audio',
};

export function StatusBadge({ status }) {
  const style = STATUS_STYLES[status] || STATUS_STYLES.DRAFT;
  const label = STATUS_LABELS[status] || status;
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${style}`}>
      {label}
    </span>
  );
}
