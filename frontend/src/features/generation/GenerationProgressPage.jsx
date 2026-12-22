import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Circle,
  Film,
  Loader2,
  RefreshCw,
  XCircle,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ProjectStepper } from '../../components/ProjectStepper';
import { ErrorBanner, LoadingState } from '../../components/States';
import { StatusBadge } from '../../components/StatusBadge';
import { JOB_STAGE_SEQUENCE } from '../../constants/options';
import { jobsService, projectsService } from '../../services';

const ACTIVE_STATES = new Set([
  'QUEUED',
  'VALIDATING',
  'GENERATING_VOICE',
  'RENDERING_PPT',
  'RENDERING_VIDEO',
  'VALIDATING_OUTPUT',
]);

export function GenerationProgressPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [job, setJob] = useState(null);
  const [starting, setStarting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadState = useCallback(async () => {
    const [proj, latestRes] = await Promise.all([
      projectsService.get(projectId),
      jobsService.getLatestOutputJob(projectId).catch(() => ({ job: null })),
    ]);
    setProject(proj);
    setJob(latestRes?.job || null);
    return { proj, latestJob: latestRes?.job || null };
  }, [projectId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      projectsService.get(projectId),
      jobsService.getLatestOutputJob(projectId).catch(() => ({ job: null })),
    ])
      .then(([proj, latestRes]) => {
        if (!active) return;
        setProject(proj);
        setJob(latestRes?.job || null);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId]);

  const currentState = job?.state || 'READY';
  const isRunning = ACTIVE_STATES.has(currentState);

  useEffect(() => {
    if (!isRunning || !job?.id) return undefined;

    const timer = setInterval(async () => {
      try {
        const updated = await jobsService.getJob(job.id);
        setJob(updated);
        if (['COMPLETED', 'FAILED', 'CANCELLED'].includes(updated.state)) {
          clearInterval(timer);
          await loadState();
          if (updated.state === 'FAILED') {
            setError(updated.error_message || 'Video rendering failed.');
          }
        }
      } catch (err) {
        clearInterval(timer);
        setError(err.message);
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [isRunning, job?.id, loadState]);

  const activeOrderKey = currentState === 'RENDERING_PPT' ? 'RENDERING_VIDEO' : currentState;
  const activeIdx = JOB_STAGE_SEQUENCE.findIndex((s) => s.key === activeOrderKey);

  const handleStartOrRetry = async () => {
    setError('');
    setStarting(true);
    try {
      const created = await jobsService.generateOutput(projectId);
      setJob(created);
      if (created.state === 'FAILED') {
        setError(created.error_message || 'Video rendering failed.');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setStarting(false);
    }
  };

  const handleCancel = async () => {
    if (!job?.id) return;
    setError('');
    try {
      const cancelled = await jobsService.cancelJob(job.id);
      setJob(cancelled);
    } catch (err) {
      setError(err.message);
    }
  };

  const stageMessage =
    job?.progress_stage ||
    'Ready to combine your approved slides and F5-TTS voice narration into a single .mp4 video.';

  const progressPct =
    job?.progress_total > 0
      ? Math.min(100, Math.round((job.progress_completed / job.progress_total) * 100))
      : currentState === 'COMPLETED'
        ? 100
        : 0;

  return (
    <AppShell
      title={project ? `${project.title} — Video Generation` : 'Narrated Video Generation'}
      subtitle="Renders slides and your synchronized F5-TTS voice narration into one downloadable 720p .mp4 video"
    >
      <ProjectStepper projectId={projectId} currentStep="progress" project={project} />

      {loading ? (
        <LoadingState title="Loading video generation status..." />
      ) : (
        <div className="mx-auto max-w-3xl space-y-6">
          <ErrorBanner message={error} onDismiss={() => setError('')} />

          <div className="app-card p-6 sm:p-8">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--accent)]">
                  MP4 Video Pipeline
                </p>
                <p className="mt-1 text-base font-semibold text-[var(--text)]">{stageMessage}</p>
                {job?.progress_total > 0 && (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    Progress: {job.progress_completed}/{job.progress_total} step(s)
                  </p>
                )}
              </div>
              <StatusBadge status={currentState} />
            </div>

            {job && (
              <div className="mt-4 h-2 w-full overflow-hidden rounded-full bg-[var(--border)]">
                <div className="h-full bg-[var(--accent)] transition-all" style={{ width: `${progressPct}%` }} />
              </div>
            )}

            {currentState === 'FAILED' && (
              <div className="mt-5 flex items-start gap-3 rounded-[var(--radius-control)] border border-[var(--border)] border-l-4 border-l-[var(--error)] bg-[var(--error-soft)] p-4 text-sm text-[var(--error)]">
                <AlertTriangle size={18} strokeWidth={1.75} className="mt-0.5 shrink-0" />
                <div>
                  <p className="font-semibold text-[var(--text)]">Video Generation Failed</p>
                  <p className="mt-0.5 text-xs">{job?.error_message || stageMessage}</p>
                </div>
              </div>
            )}

            <ol className="mt-6 space-y-2.5">
              {JOB_STAGE_SEQUENCE.map((stage, idx) => {
                const isDone =
                  currentState === 'COMPLETED' || (activeIdx > idx && currentState !== 'FAILED');
                const isActive =
                  activeIdx === idx && !['COMPLETED', 'FAILED', 'CANCELLED'].includes(currentState);
                return (
                  <li
                    key={stage.key}
                    className={`flex items-center justify-between rounded-[var(--radius-control)] border px-4 py-3 text-sm ${
                      isActive
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                        : isDone
                          ? 'border-[var(--border)] bg-[var(--success-soft)] text-[var(--success)]'
                          : 'border-[var(--border)] bg-[var(--bg)] text-[var(--text-muted)]'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      {isDone ? (
                        <CheckCircle2 size={16} strokeWidth={1.75} className="text-[var(--success)]" />
                      ) : isActive ? (
                        <Loader2 size={16} strokeWidth={1.75} className="animate-spin text-[var(--accent)]" />
                      ) : (
                        <Circle size={16} strokeWidth={1.75} className="text-[var(--border)]" />
                      )}
                      <span>{stage.label}</span>
                    </div>
                    <span className="text-xs opacity-80">{stage.key}</span>
                  </li>
                );
              })}
            </ol>

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-5">
              <div className="flex flex-wrap gap-2">
                {isRunning && (
                  <button type="button" onClick={handleCancel} className="btn-danger px-3.5 py-2 text-xs">
                    <XCircle size={14} strokeWidth={1.75} />
                    Cancel Job
                  </button>
                )}

                {(!job || currentState === 'FAILED' || currentState === 'CANCELLED') && (
                  <button
                    type="button"
                    disabled={starting}
                    onClick={handleStartOrRetry}
                    className="btn-primary px-4 py-2 text-xs"
                  >
                    {starting ? (
                      <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />
                    ) : currentState === 'FAILED' || currentState === 'CANCELLED' ? (
                      <RefreshCw size={14} strokeWidth={1.75} />
                    ) : (
                      <Film size={14} strokeWidth={1.75} />
                    )}
                    {currentState === 'FAILED' || currentState === 'CANCELLED'
                      ? 'Retry Video Render'
                      : 'Render Narrated Video (.mp4)'}
                  </button>
                )}

                {currentState === 'COMPLETED' && (
                  <button
                    type="button"
                    disabled={starting}
                    onClick={handleStartOrRetry}
                    className="btn-secondary px-3.5 py-2 text-xs"
                  >
                    <RefreshCw size={14} strokeWidth={1.75} />
                    Re-render Video
                  </button>
                )}
              </div>

              {currentState === 'COMPLETED' ? (
                <Link to={`/projects/${projectId}/result`} className="btn-primary px-5 py-2 text-sm">
                  <span>Watch &amp; Download Video (.mp4)</span>
                  <ArrowRight size={16} strokeWidth={1.75} />
                </Link>
              ) : (
                <button
                  type="button"
                  onClick={() => navigate(`/projects/${projectId}/voice-preview`)}
                  className="text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text)]"
                >
                  ← Back to Voice Studio
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
