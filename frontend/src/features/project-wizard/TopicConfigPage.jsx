import { ArrowRight, Loader2, RefreshCw, Save } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ProjectStepper } from '../../components/ProjectStepper';
import { ErrorBanner, LoadingState } from '../../components/States';
import { StatusBadge } from '../../components/StatusBadge';
import {
  AUDIENCE_OPTIONS,
  DURATION_PRESETS,
  LANGUAGE_OPTIONS,
  STYLE_OPTIONS,
} from '../../constants/options';
import { contentService, jobsService, projectsService } from '../../services';

export function TopicConfigPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [form, setForm] = useState({
    title: '',
    topic: '',
    audience: 'general',
    language: 'en',
    style: 'educational',
    target_duration_seconds: 300,
    requested_slide_count: '',
    additional_instructions: '',
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [generatingJob, setGeneratingJob] = useState(null);
  const [error, setError] = useState('');
  const [fieldError, setFieldError] = useState('');

  useEffect(() => {
    let active = true;
    projectsService
      .get(projectId)
      .then((proj) => {
        if (!active) return;
        setProject(proj);
        setForm({
          title: proj.title || '',
          topic: proj.topic || '',
          audience: proj.audience || 'general',
          language: proj.language || 'en',
          style: proj.style || 'educational',
          target_duration_seconds: proj.target_duration_seconds || 300,
          requested_slide_count: proj.requested_slide_count ?? '',
          additional_instructions: proj.additional_instructions || '',
        });
      })
      .catch((err) => active && setError(err.message))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [projectId]);

  useEffect(() => {
    if (!generatingJob) return undefined;
    if (['AWAITING_USER_REVIEW', 'COMPLETED', 'FAILED', 'CANCELLED'].includes(generatingJob.state)) {
      return undefined;
    }

    const timer = setInterval(async () => {
      try {
        const updated = await jobsService.getJob(generatingJob.id || generatingJob.job_id);
        setGeneratingJob(updated);
        if (updated.state === 'AWAITING_USER_REVIEW' || updated.state === 'COMPLETED') {
          clearInterval(timer);
          navigate(`/projects/${projectId}/content-review`);
        } else if (updated.state === 'FAILED') {
          clearInterval(timer);
          setError(updated.error_message || 'Content generation failed.');
        }
      } catch (err) {
        clearInterval(timer);
        setError(err.message);
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [generatingJob, navigate, projectId]);

  const buildPayload = () => ({
    ...form,
    requested_slide_count: form.requested_slide_count === '' ? null : Number(form.requested_slide_count),
  });

  const handleSave = async (goNext = false) => {
    setFieldError('');
    setError('');
    if (!form.topic.trim() || form.topic.trim().length < 5) {
      setFieldError('Topic must be at least 5 characters.');
      return;
    }
    setSaving(true);
    try {
      const updated = await projectsService.update(projectId, buildPayload());
      setProject(updated);
      if (goNext) {
        navigate(`/projects/${projectId}/voice-upload`);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleGenerateNow = async () => {
    setFieldError('');
    setError('');
    if (!form.topic.trim() || form.topic.trim().length < 5) {
      setFieldError('Topic must be at least 5 characters.');
      return;
    }
    setSaving(true);
    try {
      const job = await contentService.generateContent(projectId, buildPayload());
      setGeneratingJob({ id: job.job_id, ...job });
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell
      title={project ? project.title : 'Topic Configuration'}
      subtitle="Configure topic, audience, style, duration/slide count, and optional instructions"
    >
      <ProjectStepper projectId={projectId} currentStep="topic" project={project} />

      {loading ? (
        <LoadingState title="Loading project configuration..." />
      ) : error && !project ? (
        <ErrorBanner message={error} />
      ) : (
        <div className="app-card mx-auto max-w-3xl p-6 sm:p-8">
          <div className="mb-4">
            <ErrorBanner message={error} onDismiss={() => setError('')} />
          </div>

          {generatingJob && !['FAILED', 'CANCELLED'].includes(generatingJob.state) && (
            <div className="app-card mb-5 flex items-center justify-between gap-3 border-l-4 border-l-[var(--accent)] p-4 text-sm">
              <div className="flex items-center gap-3">
                <Loader2 size={18} strokeWidth={1.75} className="animate-spin text-[var(--accent)]" />
                <div>
                  <p className="font-semibold text-[var(--text)]">Researching &amp; Drafting Presentation</p>
                  <p className="text-xs text-[var(--text-muted)]">{generatingJob.progress_stage}</p>
                </div>
              </div>
              <StatusBadge status={generatingJob.state} />
            </div>
          )}

          <div className="space-y-5">
            <div>
              <label htmlFor="cfg-title" className="block text-sm font-medium text-[var(--text)]">
                Presentation Title
              </label>
              <input
                id="cfg-title"
                type="text"
                value={form.title}
                onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
                className="app-input mt-1.5 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="cfg-topic" className="block text-sm font-medium text-[var(--text)]">
                Authoritative Topic Prompt <span className="text-[var(--error)]">*</span>
              </label>
              <textarea
                id="cfg-topic"
                rows={3}
                value={form.topic}
                onChange={(e) => setForm((f) => ({ ...f, topic: e.target.value }))}
                className="app-input mt-1.5 px-3 py-2 text-sm"
              />
              {fieldError && <p className="mt-1 text-xs text-[var(--error)]">{fieldError}</p>}
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label htmlFor="cfg-audience" className="block text-sm font-medium text-[var(--text)]">
                  Target Audience
                </label>
                <select
                  id="cfg-audience"
                  value={form.audience}
                  onChange={(e) => setForm((f) => ({ ...f, audience: e.target.value }))}
                  className="app-input mt-1.5 px-3 py-2 text-sm"
                >
                  {AUDIENCE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="cfg-style" className="block text-sm font-medium text-[var(--text)]">
                  Style
                </label>
                <select
                  id="cfg-style"
                  value={form.style}
                  onChange={(e) => setForm((f) => ({ ...f, style: e.target.value }))}
                  className="app-input mt-1.5 px-3 py-2 text-sm"
                >
                  {STYLE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="cfg-language" className="block text-sm font-medium text-[var(--text)]">
                  Language
                </label>
                <select
                  id="cfg-language"
                  value={form.language}
                  onChange={(e) => setForm((f) => ({ ...f, language: e.target.value }))}
                  className="app-input mt-1.5 px-3 py-2 text-sm"
                >
                  {LANGUAGE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <span className="block text-sm font-medium text-[var(--text)]">
                Target Duration &amp; Slide Count
              </span>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {DURATION_PRESETS.map((preset) => (
                  <button
                    key={preset.seconds}
                    type="button"
                    onClick={() => setForm((f) => ({ ...f, target_duration_seconds: preset.seconds }))}
                    className={`rounded-[var(--radius-control)] border px-3.5 py-2 text-xs font-medium transition-colors duration-150 ${
                      Number(form.target_duration_seconds) === preset.seconds
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                        : 'border-[var(--border)] bg-[var(--surface)] text-[var(--text)] hover:border-[var(--accent)]'
                    }`}
                  >
                    {preset.label} ({preset.slidesHint})
                  </button>
                ))}
                <input
                  aria-label="Custom duration in seconds"
                  type="number"
                  min={60}
                  max={1800}
                  step={30}
                  value={form.target_duration_seconds}
                  onChange={(e) => setForm((f) => ({ ...f, target_duration_seconds: Number(e.target.value) }))}
                  className="app-input !w-24 px-3 py-2 text-xs"
                />
                <input
                  aria-label="Requested slide count"
                  type="number"
                  min={3}
                  max={25}
                  value={form.requested_slide_count}
                  onChange={(e) => setForm((f) => ({ ...f, requested_slide_count: e.target.value }))}
                  placeholder="Slides (auto)"
                  className="app-input !w-28 px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div>
              <label htmlFor="cfg-instructions" className="block text-sm font-medium text-[var(--text)]">
                Additional Instructions (Optional)
              </label>
              <textarea
                id="cfg-instructions"
                rows={2}
                value={form.additional_instructions}
                onChange={(e) => setForm((f) => ({ ...f, additional_instructions: e.target.value }))}
                placeholder="Specific focus areas, examples, or tone preferences..."
                className="app-input mt-1.5 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-5">
            <button
              type="button"
              disabled={saving}
              onClick={() => handleSave(false)}
              className="btn-secondary px-4 py-2 text-sm"
            >
              {saving ? (
                <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
              ) : (
                <Save size={16} strokeWidth={1.75} />
              )}
              Save Changes
            </button>

            <div className="flex flex-wrap gap-2.5">
              <button
                type="button"
                disabled={saving}
                onClick={() => handleSave(true)}
                className="btn-primary px-5 py-2 text-sm"
              >
                <span>Save &amp; Continue to Voice Ref</span>
                <ArrowRight size={16} strokeWidth={1.75} />
              </button>

              {project?.has_voice_reference && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={handleGenerateNow}
                  className="btn-secondary px-4 py-2 text-sm"
                >
                  <RefreshCw size={16} strokeWidth={1.75} />
                  Regenerate Content Draft
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
