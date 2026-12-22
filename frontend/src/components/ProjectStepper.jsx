import { Check, Lock } from 'lucide-react';
import { Link } from 'react-router-dom';

export function ProjectStepper({ projectId, currentStep, project = null }) {
  const steps = [
    { key: 'topic', label: 'Topic', path: `/projects/${projectId}/topic` },
    { key: 'voice', label: 'Voice Ref', path: `/projects/${projectId}/voice-upload` },
    { key: 'output', label: 'Output', path: `/projects/${projectId}/output-format` },
    { key: 'review', label: 'Content Review', path: `/projects/${projectId}/content-review` },
    { key: 'preview', label: 'Voice Preview', path: `/projects/${projectId}/voice-preview` },
    { key: 'progress', label: 'Generate', path: `/projects/${projectId}/progress` },
    { key: 'result', label: 'Download', path: `/projects/${projectId}/result` },
  ];

  const activeIdx = steps.findIndex((s) => s.key === currentStep);

  const topicDone = project ? Boolean(project.topic?.trim()?.length >= 5) : activeIdx > 0;
  const voiceDone = project
    ? topicDone && Boolean(project.has_voice_reference && project.voice_reference?.reference_text?.trim())
    : activeIdx > 1;
  const outputDone = project ? voiceDone && Boolean(project.has_generated_draft) : activeIdx > 2;
  const reviewDone = project ? outputDone && project.approval_status === 'APPROVED' : activeIdx > 3;
  const previewDone = project
    ? reviewDone && Boolean(project.has_ready_narration || project.has_rendered_video || project.status === 'COMPLETED')
    : activeIdx > 4;
  const generateDone = project
    ? previewDone && Boolean(project.has_rendered_video || project.status === 'COMPLETED')
    : activeIdx > 5;
  const downloadDone = project
    ? generateDone && Boolean(project.has_rendered_video || project.status === 'COMPLETED')
    : false;

  const stepDone = [topicDone, voiceDone, outputDone, reviewDone, previewDone, generateDone, downloadDone];
  const firstIncomplete = stepDone.findIndex((done) => !done);
  const maxUnlockedIdx = firstIncomplete === -1 ? steps.length - 1 : firstIncomplete;

  return (
    <nav aria-label="Project workflow steps" className="mb-6">
      <ol className="flex flex-wrap items-center gap-2">
        {steps.map((step, idx) => {
          const isCurrent = idx === activeIdx;
          const isCompleted = stepDone[idx] && !isCurrent;
          const isAccessible = idx <= maxUnlockedIdx || isCurrent;

          const containerClass = `inline-flex items-center gap-2 rounded-[var(--radius-control)] border px-3 py-1.5 text-xs font-medium transition-colors duration-150 ${
            isCurrent
              ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
              : isCompleted
                ? 'border-[var(--border)] bg-[var(--surface)] text-[var(--text)] hover:border-[var(--text-muted)]'
                : isAccessible
                  ? 'border-[var(--border)] bg-[var(--surface)] text-[var(--text)] hover:border-[var(--accent)]'
                  : 'cursor-not-allowed border-[var(--border)] bg-[var(--surface-muted)] text-[var(--text-muted)]'
          }`;

          const circle = (
            <span
              className={`flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-semibold ${
                isCurrent
                  ? 'bg-[var(--accent)] text-[var(--surface)]'
                  : isCompleted
                    ? 'bg-[var(--success)] text-[var(--surface)]'
                    : isAccessible
                      ? 'bg-[var(--surface-muted)] text-[var(--text)]'
                      : 'bg-[var(--border)] text-[var(--text-muted)]'
              }`}
            >
              {isCompleted ? (
                <Check size={12} strokeWidth={2} />
              ) : !isAccessible ? (
                <Lock size={11} strokeWidth={1.75} />
              ) : (
                idx + 1
              )}
            </span>
          );

          return (
            <li key={step.key} className="flex items-center gap-2">
              {isAccessible ? (
                <Link
                  to={step.path}
                  aria-current={isCurrent ? 'step' : undefined}
                  className={containerClass}
                >
                  {circle}
                  <span>{step.label}</span>
                </Link>
              ) : (
                <span
                  aria-disabled="true"
                  title="Complete previous steps in order first"
                  className={containerClass}
                >
                  {circle}
                  <span>{step.label}</span>
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
