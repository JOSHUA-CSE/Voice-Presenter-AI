import { ArrowRight, Check, Film, Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ProjectStepper } from '../../components/ProjectStepper';
import { ErrorBanner, LoadingState } from '../../components/States';
import { StatusBadge } from '../../components/StatusBadge';
import { OUTPUT_FORMATS, PRESENTATION_THEMES } from '../../constants/options';
import { contentService, jobsService, projectsService } from '../../services';

export function OutputFormatPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [theme, setTheme] = useState('executive_slate');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    projectsService
      .get(projectId)
      .then((proj) => {
        if (!active) return;
        setProject(proj);
        setTheme(proj.theme || 'executive_slate');
      })
      .catch((err) => active && setError(err.message))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [projectId]);

  useEffect(() => {
    if (!job) return undefined;
    if (['AWAITING_USER_REVIEW', 'COMPLETED', 'FAILED', 'CANCELLED'].includes(job.state)) {
      return undefined;
    }

    const timer = setInterval(async () => {
      try {
        const updated = await jobsService.getJob(job.id || job.job_id);
        setJob(updated);
        if (updated.state === 'AWAITING_USER_REVIEW' || updated.state === 'COMPLETED') {
          clearInterval(timer);
          navigate(`/projects/${projectId}/content-review`);
        } else if (updated.state === 'FAILED') {
          clearInterval(timer);
          setSaving(false);
          setError(updated.error_message || 'Content generation failed.');
        }
      } catch (err) {
        clearInterval(timer);
        setSaving(false);
        setError(err.message);
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [job, navigate, projectId]);

  const handleContinue = async () => {
    setError('');
    setSaving(true);
    try {
      await projectsService.update(projectId, { output_format: 'VIDEO', theme });
      const createdJob = await contentService.generateContent(projectId);
      setJob({ id: createdJob.job_id, ...createdJob });
    } catch (err) {
      setSaving(false);
      setError(err.message);
    }
  };

  const deliverable = OUTPUT_FORMATS[0];

  return (
    <AppShell
      title={project ? `${project.title} — Output & Theme` : 'Output & Visual Theme'}
      subtitle="Choose your visual presentation theme for your narrated MP4 presentation video"
    >
      <ProjectStepper projectId={projectId} currentStep="output" project={project} />

      {loading ? (
        <LoadingState title="Loading output options..." />
      ) : (
        <div className="mx-auto max-w-4xl space-y-6">
          <ErrorBanner message={error} onDismiss={() => setError('')} />

          {job && !['FAILED', 'CANCELLED'].includes(job.state) && (
            <div className="app-card flex items-center justify-between gap-3 border-l-4 border-l-[var(--accent)] p-4 text-sm">
              <div className="flex items-center gap-3">
                <Loader2 size={18} strokeWidth={1.75} className="animate-spin text-[var(--accent)]" />
                <div>
                  <p className="font-semibold text-[var(--text)]">
                    Running Tavily Research &amp; AI Content Generation
                  </p>
                  <p className="text-xs text-[var(--text-muted)]">{job.progress_stage}</p>
                </div>
              </div>
              <StatusBadge status={job.state} />
            </div>
          )}

          <section className="app-card p-6">
            <h2 className="text-lg font-semibold text-[var(--text)]">Output Format</h2>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Slides and your cloned F5-TTS narration are combined into a single 720p MP4 video.
            </p>

            <div className="mt-4 rounded-[var(--radius-control)] border border-[var(--accent)] bg-[var(--accent-soft)] p-5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 font-semibold text-[var(--text)]">
                  <Film size={18} strokeWidth={1.75} className="text-[var(--accent)]" />
                  <span>{deliverable.label}</span>
                </div>
                <span className="rounded-full bg-[var(--accent)] px-2.5 py-0.5 text-xs font-medium text-[var(--surface)]">
                  Included
                </span>
              </div>
              <p className="mt-1.5 text-xs text-[var(--text-muted)]">{deliverable.subtitle}</p>
              <ul className="mt-3 space-y-1.5 text-xs text-[var(--text)]">
                {deliverable.highlights.map((h) => (
                  <li key={h} className="flex items-start gap-2">
                    <Check size={14} strokeWidth={2} className="mt-0.5 shrink-0 text-[var(--success)]" />
                    <span>{h}</span>
                  </li>
                ))}
              </ul>
            </div>
          </section>

          <section className="app-card p-6">
            <h2 className="text-lg font-semibold text-[var(--text)]">Visual Presentation Theme</h2>
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              {PRESENTATION_THEMES.map((t) => {
                const selected = theme === t.value;
                return (
                  <button
                    key={t.value}
                    type="button"
                    onClick={() => setTheme(t.value)}
                    aria-pressed={selected}
                    className={`rounded-[var(--radius-control)] border p-4 text-left transition-colors duration-150 ${
                      selected
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                        : 'border-[var(--border)] bg-[var(--surface)] hover:border-[var(--accent)]'
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      {t.swatchClasses.map((cls) => (
                        <span
                          key={cls}
                          className={`h-4 w-4 rounded-full border border-[var(--border)] ${cls}`}
                        />
                      ))}
                    </div>
                    <p className="mt-3 text-sm font-semibold text-[var(--text)]">{t.name}</p>
                    <p className="mt-1 text-xs text-[var(--text-muted)]">{t.description}</p>
                  </button>
                );
              })}
            </div>

            <div className="mt-6 flex justify-end border-t border-[var(--border)] pt-5">
              <button
                type="button"
                disabled={saving}
                onClick={handleContinue}
                className="btn-primary px-5 py-2.5 text-sm"
              >
                {saving && <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />}
                <span>Save &amp; Generate Presentation Content</span>
                <ArrowRight size={16} strokeWidth={1.75} />
              </button>
            </div>
          </section>
        </div>
      )}
    </AppShell>
  );
}
