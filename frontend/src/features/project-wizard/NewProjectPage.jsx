import { ArrowRight, Loader2 } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ErrorBanner } from '../../components/States';
import {
  AUDIENCE_OPTIONS,
  DURATION_PRESETS,
  LANGUAGE_OPTIONS,
  STYLE_OPTIONS,
} from '../../constants/options';
import { projectsService } from '../../services';

export function NewProjectPage() {
  const navigate = useNavigate();

  const [form, setForm] = useState({
    title: '',
    topic: '',
    audience: 'general',
    language: 'en',
    style: 'educational',
    target_duration_seconds: 300,
    requested_slide_count: '',
    additional_instructions: '',
    output_format: 'VIDEO',
    theme: 'executive_slate',
  });
  const [errors, setErrors] = useState({});
  const [submitError, setSubmitError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const validate = () => {
    const errs = {};
    if (!form.topic.trim() || form.topic.trim().length < 5) {
      errs.topic = 'Please enter a presentation topic (at least 5 characters).';
    } else if (form.topic.trim().length > 500) {
      errs.topic = 'Topic cannot exceed 500 characters.';
    }
    const dur = Number(form.target_duration_seconds);
    if (!Number.isFinite(dur) || dur < 60 || dur > 1800) {
      errs.target_duration_seconds = 'Duration must be between 60 and 1800 seconds (1–30 minutes).';
    }
    if (form.requested_slide_count !== '') {
      const count = Number(form.requested_slide_count);
      if (!Number.isInteger(count) || count < 3 || count > 25) {
        errs.requested_slide_count = 'Slide count must be between 3 and 25 slides.';
      }
    }
    return errs;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitError('');
    const errs = validate();
    setErrors(errs);
    if (Object.keys(errs).length > 0) return;

    setSubmitting(true);
    try {
      const payload = {
        ...form,
        requested_slide_count: form.requested_slide_count === '' ? null : Number(form.requested_slide_count),
      };
      const created = await projectsService.create(payload);
      navigate(`/projects/${created.id}/voice-upload`);
    } catch (err) {
      setSubmitError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell
      title="Create New Project"
      subtitle="Define your topic, audience, style, and target duration or slide count"
    >
      <div className="app-card mx-auto max-w-3xl p-6 sm:p-8">
        <p className="mb-5 text-xs font-semibold uppercase tracking-wide text-[var(--accent)]">
          Step 1 — Topic &amp; Presentation Setup
        </p>

        <div className="mb-5">
          <ErrorBanner message={submitError} onDismiss={() => setSubmitError('')} />
        </div>

        <form onSubmit={handleSubmit} noValidate className="space-y-5">
          <div>
            <label htmlFor="new-topic" className="block text-sm font-medium text-[var(--text)]">
              Presentation Topic <span className="text-[var(--error)]">*</span>
            </label>
            <p className="mt-0.5 text-xs text-[var(--text-muted)]">
              This typed topic is used for web research and slide script generation.
            </p>
            <textarea
              id="new-topic"
              rows={3}
              value={form.topic}
              onChange={(e) => setForm((f) => ({ ...f, topic: e.target.value }))}
              aria-invalid={Boolean(errors.topic)}
              placeholder="e.g., How Retrieval-Augmented Generation Reduces Hallucinations in Enterprise Search"
              className="app-input mt-1.5 px-3 py-2 text-sm"
            />
            {errors.topic && <p className="mt-1 text-xs text-[var(--error)]">{errors.topic}</p>}
          </div>

          <div>
            <label htmlFor="new-title" className="block text-sm font-medium text-[var(--text)]">
              Project Title (Optional)
            </label>
            <input
              id="new-title"
              type="text"
              value={form.title}
              onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
              placeholder="Auto-derived from topic if left blank"
              className="app-input mt-1.5 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="new-audience" className="block text-sm font-medium text-[var(--text)]">
                Target Audience
              </label>
              <select
                id="new-audience"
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
              <label htmlFor="new-style" className="block text-sm font-medium text-[var(--text)]">
                Presentation Style
              </label>
              <select
                id="new-style"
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
              <label htmlFor="new-language" className="block text-sm font-medium text-[var(--text)]">
                Language
              </label>
              <select
                id="new-language"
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
              Presentation Duration &amp; Slide Count
            </span>
            <div className="mt-2 grid grid-cols-3 gap-3">
              {DURATION_PRESETS.map((preset) => {
                const selected = Number(form.target_duration_seconds) === preset.seconds;
                return (
                  <button
                    key={preset.seconds}
                    type="button"
                    onClick={() => setForm((f) => ({ ...f, target_duration_seconds: preset.seconds }))}
                    className={`rounded-[var(--radius-control)] border p-3 text-left transition-colors duration-150 ${
                      selected
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                        : 'border-[var(--border)] bg-[var(--surface)] text-[var(--text)] hover:border-[var(--accent)]'
                    }`}
                  >
                    <p className="text-sm font-semibold">{preset.label}</p>
                    <p className="text-xs text-[var(--text-muted)]">{preset.slidesHint}</p>
                  </button>
                );
              })}
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-4">
              <div className="flex items-center gap-2">
                <label htmlFor="custom-duration" className="text-xs font-medium text-[var(--text-muted)]">
                  Duration (seconds):
                </label>
                <input
                  id="custom-duration"
                  type="number"
                  min={60}
                  max={1800}
                  step={30}
                  value={form.target_duration_seconds}
                  onChange={(e) => setForm((f) => ({ ...f, target_duration_seconds: Number(e.target.value) }))}
                  className="app-input !w-24 px-2.5 py-1.5 text-sm"
                />
              </div>

              <div className="flex items-center gap-2">
                <label htmlFor="slide-count" className="text-xs font-medium text-[var(--text-muted)]">
                  Slides (optional, 3–25):
                </label>
                <input
                  id="slide-count"
                  type="number"
                  min={3}
                  max={25}
                  value={form.requested_slide_count}
                  onChange={(e) => setForm((f) => ({ ...f, requested_slide_count: e.target.value }))}
                  placeholder="Auto"
                  className="app-input !w-24 px-2.5 py-1.5 text-sm"
                />
              </div>
            </div>
            {errors.target_duration_seconds && (
              <p className="mt-1 text-xs text-[var(--error)]">{errors.target_duration_seconds}</p>
            )}
            {errors.requested_slide_count && (
              <p className="mt-1 text-xs text-[var(--error)]">{errors.requested_slide_count}</p>
            )}
          </div>

          <div>
            <label htmlFor="new-instructions" className="block text-sm font-medium text-[var(--text)]">
              Additional Instructions (Optional)
            </label>
            <textarea
              id="new-instructions"
              rows={2}
              value={form.additional_instructions}
              onChange={(e) => setForm((f) => ({ ...f, additional_instructions: e.target.value }))}
              placeholder="e.g., Include real-world healthcare case studies and avoid heavy mathematical formulas."
              className="app-input mt-1.5 px-3 py-2 text-sm"
            />
          </div>

          <div className="flex justify-end border-t border-[var(--border)] pt-5">
            <button type="submit" disabled={submitting} className="btn-primary px-5 py-2.5 text-sm">
              {submitting && <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />}
              <span>Create Project &amp; Continue to Voice Ref</span>
              <ArrowRight size={16} strokeWidth={1.75} />
            </button>
          </div>
        </form>
      </div>
    </AppShell>
  );
}
