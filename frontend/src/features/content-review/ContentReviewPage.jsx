import {
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  ExternalLink,
  FileText,
  GripVertical,
  History,
  Image,
  LayoutGrid,
  Loader2,
  MessageSquareWarning,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  Trash2,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ProjectStepper } from '../../components/ProjectStepper';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/States';
import { StatusBadge } from '../../components/StatusBadge';
import { StudioToast } from '../../components/StudioPrimitives';
import { contentService, jobsService, projectsService } from '../../services';

function countWords(text) {
  return String(text || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean).length;
}

function estimateSecondsFromText(text) {
  const words = countWords(text);
  if (words === 0) return 0;
  return Math.max(8, Math.round((words / 140) * 60));
}

function formatDuration(seconds) {
  const mins = Math.floor(seconds / 60);
  const secs = Math.round(seconds % 60);
  return `${mins}m ${secs}s`;
}

export function ContentReviewPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [draft, setDraft] = useState(null);
  const [content, setContent] = useState(null);
  const [versions, setVersions] = useState([]);
  const [inspectingVersion, setInspectingVersion] = useState(null);
  const [activeTab, setActiveTab] = useState('slides'); // 'slides' | 'narration' | 'preview'
  const [previewSlideIdx, setPreviewSlideIdx] = useState(0);
  const [draggedIdx, setDraggedIdx] = useState(null);
  const [showChangesModal, setShowChangesModal] = useState(false);
  const [changeNotes, setChangeNotes] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [activeJob, setActiveJob] = useState(null);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const refreshAll = useCallback(
    async (versionOverride = null) => {
      const [proj, versRes] = await Promise.all([
        projectsService.get(projectId),
        contentService.listVersions(projectId).catch(() => ({ versions: [] })),
      ]);
      setProject(proj);
      setVersions(versRes.versions || []);
      try {
        const loadedDraft = await contentService.getDraft(projectId, versionOverride);
        setDraft(loadedDraft);
        setContent(loadedDraft.content_json);
        setInspectingVersion(versionOverride);
        setDirty(false);
      } catch {
        setDraft(null);
        setContent(null);
        setInspectingVersion(null);
      }
    },
    [projectId],
  );

  useEffect(() => {
    let active = true;
    Promise.all([
      projectsService.get(projectId),
      contentService.listVersions(projectId).catch(() => ({ versions: [] })),
    ])
      .then(async ([proj, versRes]) => {
        if (!active) return;
        setProject(proj);
        setVersions(versRes.versions || []);
        try {
          const loadedDraft = await contentService.getDraft(projectId);
          if (!active) return;
          setDraft(loadedDraft);
          setContent(loadedDraft.content_json);
          setDirty(false);
        } catch {
          if (!active) return;
          setDraft(null);
          setContent(null);
        }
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

  useEffect(() => {
    if (!activeJob) return undefined;
    if (['AWAITING_USER_REVIEW', 'COMPLETED', 'FAILED', 'CANCELLED'].includes(activeJob.state)) {
      return undefined;
    }

    const timer = setInterval(async () => {
      try {
        const updated = await jobsService.getJob(activeJob.id || activeJob.job_id);
        setActiveJob(updated);
        if (updated.state === 'AWAITING_USER_REVIEW' || updated.state === 'COMPLETED') {
          clearInterval(timer);
          await refreshAll();
          setNotice(`Generated presentation draft v${updated.draft_version || 1} from web research & AI drafting.`);
        } else if (updated.state === 'FAILED') {
          clearInterval(timer);
          setError(updated.error_message || 'Presentation generation failed.');
        }
      } catch (err) {
        clearInterval(timer);
        setError(err.message);
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [activeJob, refreshAll]);

  const estimatedTotalSeconds = useMemo(() => {
    if (!content?.slides) return 0;
    return content.slides.reduce(
      (sum, slide) => sum + estimateSecondsFromText(slide.narration_text),
      0,
    );
  }, [content]);

  const narrationWarnings = useMemo(() => {
    if (!content?.slides) return [];
    const warnings = [];
    content.slides.forEach((s, idx) => {
      const words = countWords(s.narration_text);
      const secs = estimateSecondsFromText(s.narration_text);
      if (words === 0) {
        warnings.push(`Slide ${idx + 1} (${s.title}) has an empty narration script.`);
      } else if (secs > 180) {
        warnings.push(`Slide ${idx + 1} (${s.title}) narration is very long (~${formatDuration(secs)}).`);
      }
    });
    const target = project?.target_duration_seconds || 300;
    if (estimatedTotalSeconds > target * 1.35) {
      warnings.push(
        `Total narration (~${formatDuration(estimatedTotalSeconds)}) exceeds target (${formatDuration(target)}) by >35%.`,
      );
    }
    return warnings;
  }, [content, estimatedTotalSeconds, project]);

  const isReadOnlySnapshot = Boolean(
    inspectingVersion && draft && inspectingVersion !== draft.active_version,
  );

  const handleGenerateOrRegenerate = async (isRegenerate = false) => {
    setError('');
    setNotice('');
    try {
      const job = isRegenerate
        ? await contentService.regenerateContent(projectId)
        : await contentService.generateContent(projectId);
      setActiveJob({ id: job.job_id, ...job });
    } catch (err) {
      setError(err.message);
    }
  };

  const updateSlideLocal = (slideIdx, patch) => {
    if (isReadOnlySnapshot) return;
    setDirty(true);
    setNotice('');
    setContent((prev) => ({
      ...prev,
      slides: prev.slides.map((s, idx) => (idx === slideIdx ? { ...s, ...patch } : s)),
    }));
  };

  const handleMoveSlide = (fromIdx, toIdx) => {
    if (isReadOnlySnapshot) return;
    if (toIdx < 0 || toIdx >= content.slides.length || fromIdx === toIdx) return;
    setDirty(true);
    setNotice('');
    setContent((prev) => {
      const next = [...prev.slides];
      const [moved] = next.splice(fromIdx, 1);
      next.splice(toIdx, 0, moved);
      return {
        ...prev,
        slides: next.map((s, i) => ({ ...s, slide_order: i + 1 })),
      };
    });
  };

  const handleAddSlide = async () => {
    if (isReadOnlySnapshot) return;
    setSaving(true);
    setError('');
    try {
      let baseDraft = draft;
      if (dirty) {
        baseDraft = await contentService.saveDraft(projectId, {
          expected_version: draft.version,
          content_json: content,
        });
      }
      const updated = await contentService.addSlide(projectId, {
        title: `New Section ${(baseDraft?.content_json?.slides?.length || 0) + 1}`,
        key_points: ['Key concept', 'Supporting detail'],
        explanation: 'Add supporting details for this slide.',
        narration_text: 'Let us examine this next key point in detail.',
      });
      setDraft(updated);
      setContent(updated.content_json);
      setDirty(false);
      await refreshAll();
      setNotice(`Added new slide and saved Draft v${updated.version}.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteSlide = async (slide) => {
    if (isReadOnlySnapshot || content.slides.length <= 1) return;
    setSaving(true);
    setError('');
    try {
      if (dirty) {
        setContent((prev) => ({
          ...prev,
          slides: prev.slides
            .filter((s) => s.id !== slide.id)
            .map((s, idx) => ({ ...s, slide_order: idx + 1 })),
        }));
      } else {
        const updated = await contentService.deleteSlide(projectId, slide.id);
        setDraft(updated);
        setContent(updated.content_json);
        await refreshAll();
        setNotice(`Deleted slide and saved Draft v${updated.version}.`);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleSaveNewVersion = async () => {
    if (isReadOnlySnapshot) return;
    setSaving(true);
    setError('');
    try {
      const saved = await contentService.saveDraft(projectId, {
        expected_version: draft.version,
        content_json: content,
      });
      setDraft(saved);
      setContent(saved.content_json);
      setDirty(false);
      await refreshAll();
      setNotice(`Saved Draft v${saved.version} (previous versions preserved). Approval reset for review.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleSubmitReview = async () => {
    setSaving(true);
    setError('');
    try {
      let current = draft;
      if (dirty) {
        current = await contentService.saveDraft(projectId, {
          expected_version: draft.version,
          content_json: content,
        });
      }
      const reviewed = await contentService.submitForReview(projectId);
      setDraft(reviewed);
      setContent(reviewed.content_json);
      setDirty(false);
      await refreshAll();
      setNotice(`Draft v${current.version} submitted for review (UNDER_REVIEW).`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleApprovePresentation = async () => {
    setSaving(true);
    setError('');
    try {
      let current = draft;
      if (dirty) {
        current = await contentService.saveDraft(projectId, {
          expected_version: draft.version,
          content_json: content,
        });
      }
      const approved = await contentService.approveDraft(projectId, current.version);
      setDraft(approved);
      setContent(approved.content_json);
      setDirty(false);
      await refreshAll();
      setNotice(`Presentation Draft v${approved.version} is APPROVED and locked for voice synthesis.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleRequestChanges = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      const updated = await contentService.requestChanges(projectId, changeNotes);
      setDraft(updated);
      setContent(updated.content_json);
      setShowChangesModal(false);
      setChangeNotes('');
      await refreshAll();
      setNotice('Status set to CHANGES_REQUESTED.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleRestoreVersion = async (ver) => {
    setSaving(true);
    setError('');
    try {
      const restored = await contentService.restoreVersion(projectId, ver);
      setInspectingVersion(null);
      setDraft(restored);
      setContent(restored.content_json);
      setDirty(false);
      await refreshAll();
      setNotice(`Restored v${ver} into new Draft v${restored.version}.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const isGenerating =
    activeJob && !['AWAITING_USER_REVIEW', 'COMPLETED', 'FAILED', 'CANCELLED'].includes(activeJob.state);
  const canProceedToVoice = Boolean(draft?.is_approved && !dirty && !isReadOnlySnapshot);
  const currentPreviewSlide = content?.slides?.[previewSlideIdx] || content?.slides?.[0];

  return (
    <AppShell
      title={project ? `${project.title} — Script Review & Approval` : 'Script Review & Approval'}
      subtitle="Edit slides, review narration pacing, manage draft versions, and approve before voice generation"
    >
      <ProjectStepper projectId={projectId} currentStep="review" project={project} />

      {loading ? (
        <LoadingState title="Loading presentation draft & version history..." />
      ) : (
        <div className="space-y-6">
          <ErrorBanner message={error} onDismiss={() => setError('')} />
          <StudioToast tone="success" message={notice} onDismiss={() => setNotice('')} />

          {isGenerating && (
            <div className="app-card flex items-center justify-between gap-3 border-l-4 border-l-[var(--accent)] p-4 text-sm">
              <div className="flex items-center gap-3">
                <Loader2 size={18} strokeWidth={1.75} className="animate-spin text-[var(--accent)]" />
                <div>
                  <p className="font-semibold text-[var(--text)]">Generating Topic-Grounded Presentation</p>
                  <p className="text-xs text-[var(--text-muted)]">{activeJob.progress_stage}</p>
                </div>
              </div>
              <StatusBadge status={activeJob.state} />
            </div>
          )}

          {!content ? (
            <EmptyState
              icon={FileText}
              title="No presentation draft generated yet"
              description={`Generate a structured slide deck and narration script from your typed topic: "${project?.topic || ''}".`}
              action={
                <button
                  type="button"
                  disabled={Boolean(isGenerating)}
                  onClick={() => handleGenerateOrRegenerate(false)}
                  className="btn-primary px-5 py-2.5 text-sm"
                >
                  {isGenerating && <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />}
                  Generate Presentation Content
                </button>
              }
            />
          ) : (
            <>
              {isReadOnlySnapshot && (
                <div className="app-card flex flex-wrap items-center justify-between gap-3 border-l-4 border-l-[var(--warning)] p-4 text-sm">
                  <div className="flex items-center gap-2 text-[var(--text)]">
                    <History size={18} strokeWidth={1.75} className="text-[var(--warning)]" />
                    <span>
                      Inspecting archived snapshot <strong>v{inspectingVersion}</strong> (read-only).
                    </span>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => refreshAll(null)}
                      className="btn-secondary px-3 py-1.5 text-xs"
                    >
                      <ArrowLeft size={14} strokeWidth={1.75} />
                      Back to Active v{draft.active_version}
                    </button>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => handleRestoreVersion(inspectingVersion)}
                      className="btn-primary px-3 py-1.5 text-xs"
                    >
                      <RotateCcw size={14} strokeWidth={1.75} />
                      Restore as New Version
                    </button>
                  </div>
                </div>
              )}

              {/* Top Review & Approval Control Bar */}
              <div className="app-card p-5">
                <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="rounded-full bg-[var(--surface-muted)] px-3 py-1 text-xs font-medium text-[var(--text)]">
                        Draft v{draft.version} • {content.slides.length} Slides
                      </span>
                      <StatusBadge status={dirty ? 'DRAFT' : draft.approval_status} />
                      <span className="inline-flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
                        <Clock size={14} strokeWidth={1.75} />
                        Est. Duration: <strong className="text-[var(--text)]">{formatDuration(estimatedTotalSeconds)}</strong> (Target{' '}
                        {formatDuration(project?.target_duration_seconds || 300)})
                      </span>
                    </div>

                    {draft.review_notes && !dirty && (
                      <p className="text-xs text-[var(--warning)]">
                        <strong>Change Request Note:</strong> {draft.review_notes}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {!isReadOnlySnapshot && (
                      <>
                        <button
                          type="button"
                          disabled={saving || !dirty}
                          onClick={handleSaveNewVersion}
                          className="btn-secondary px-3 py-2 text-xs"
                        >
                          <Save size={14} strokeWidth={1.75} />
                          Save New Version
                        </button>

                        <button
                          type="button"
                          disabled={saving}
                          onClick={handleSubmitReview}
                          className="btn-secondary px-3 py-2 text-xs"
                        >
                          <Send size={14} strokeWidth={1.75} />
                          Submit for Review
                        </button>

                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => setShowChangesModal((v) => !v)}
                          className="btn-secondary px-3 py-2 text-xs text-[var(--warning)]"
                        >
                          <MessageSquareWarning size={14} strokeWidth={1.75} />
                          Request Changes
                        </button>

                        <button
                          type="button"
                          disabled={saving}
                          onClick={handleApprovePresentation}
                          className="inline-flex items-center gap-1.5 rounded-[var(--radius-control)] bg-[var(--success)] px-3.5 py-2 text-xs font-medium text-[var(--surface)] transition-opacity duration-150 hover:opacity-90 disabled:opacity-55"
                        >
                          <CheckCircle2 size={14} strokeWidth={1.75} />
                          Approve Presentation
                        </button>
                      </>
                    )}

                    <button
                      type="button"
                      disabled={!canProceedToVoice}
                      onClick={() => navigate(`/projects/${projectId}/voice-preview`)}
                      title={
                        canProceedToVoice
                          ? 'Proceed to Voice Preview'
                          : 'Approve the current draft version before voice generation'
                      }
                      className="btn-primary px-4 py-2 text-xs"
                    >
                      <span>Voice Preview</span>
                      <ArrowRight size={14} strokeWidth={1.75} />
                    </button>
                  </div>
                </div>

                {showChangesModal && (
                  <form
                    onSubmit={handleRequestChanges}
                    className="mt-4 flex flex-col gap-2 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-3 sm:flex-row"
                  >
                    <input
                      type="text"
                      value={changeNotes}
                      onChange={(e) => setChangeNotes(e.target.value)}
                      placeholder="Describe requested changes (optional)..."
                      className="app-input flex-1 px-3 py-1.5 text-xs"
                    />
                    <button type="submit" disabled={saving} className="btn-primary px-3.5 py-1.5 text-xs">
                      Mark Changes Requested
                    </button>
                  </form>
                )}

                {narrationWarnings.length > 0 && (
                  <div className="mt-4 rounded-[var(--radius-control)] border border-[var(--border)] border-l-4 border-l-[var(--warning)] bg-[var(--bg)] p-3 text-xs text-[var(--text)]">
                    <div className="flex items-center gap-1.5 font-semibold text-[var(--warning)]">
                      <AlertTriangle size={14} strokeWidth={1.75} />
                      Narration Review Warnings
                    </div>
                    <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[var(--text-muted)]">
                      {narrationWarnings.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Presentation Title + Tabs */}
                <div className="mt-5 flex flex-col justify-between gap-4 border-t border-[var(--border)] pt-4 md:flex-row md:items-end">
                  <div className="flex-1">
                    <label
                      htmlFor="presentation-title-input"
                      className="block text-xs font-medium uppercase tracking-wide text-[var(--text-muted)]"
                    >
                      Presentation Title
                    </label>
                    <input
                      id="presentation-title-input"
                      type="text"
                      disabled={isReadOnlySnapshot}
                      value={content.title}
                      onChange={(e) => {
                        setDirty(true);
                        setContent((prev) => ({ ...prev, title: e.target.value }));
                      }}
                      className="app-input mt-1 px-3 py-2 text-base font-semibold"
                    />
                  </div>

                  <div className="flex flex-wrap gap-1 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-1">
                    {[
                      { id: 'slides', label: 'Slide Editor', icon: LayoutGrid },
                      { id: 'narration', label: 'Narration Script', icon: FileText },
                      { id: 'preview', label: 'Full Preview', icon: Eye },
                    ].map((tab) => {
                      const Icon = tab.icon;
                      return (
                        <button
                          key={tab.id}
                          type="button"
                          onClick={() => setActiveTab(tab.id)}
                          className={`inline-flex items-center gap-1.5 rounded-[6px] px-3 py-1.5 text-xs font-medium transition-colors duration-150 ${
                            activeTab === tab.id
                              ? 'bg-[var(--accent)] text-[var(--surface)]'
                              : 'text-[var(--text-muted)] hover:text-[var(--text)]'
                          }`}
                        >
                          <Icon size={14} strokeWidth={1.75} />
                          {tab.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              <div className="grid gap-6 lg:grid-cols-3">
                {/* Main Workspace Area (2 cols) */}
                <div className="space-y-5 lg:col-span-2">
                  {/* TAB 1: SLIDE EDITOR */}
                  {activeTab === 'slides' && (
                    <>
                      {content.slides.map((slide, idx) => (
                        <article
                          key={`${slide.slide_id}-${idx}`}
                          draggable={!isReadOnlySnapshot}
                          onDragStart={() => setDraggedIdx(idx)}
                          onDragOver={(e) => e.preventDefault()}
                          onDrop={() => {
                            if (draggedIdx !== null) {
                              handleMoveSlide(draggedIdx, idx);
                              setDraggedIdx(null);
                            }
                          }}
                          className="app-card p-5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
                            <div className="flex items-center gap-2">
                              {!isReadOnlySnapshot && (
                                <GripVertical size={16} strokeWidth={1.75} className="cursor-grab text-[var(--text-muted)]" />
                              )}
                              <span className="rounded-full bg-[var(--accent-soft)] px-2.5 py-0.5 text-xs font-medium text-[var(--accent)]">
                                Slide {idx + 1}
                              </span>
                              <span className="text-xs font-medium uppercase tracking-wide text-[var(--text-muted)]">
                                {slide.layout}
                              </span>
                            </div>

                            <div className="flex items-center gap-1 text-xs text-[var(--text-muted)]">
                              <span className="mr-1 tabular-nums">
                                ~{estimateSecondsFromText(slide.narration_text)}s
                              </span>
                              {!isReadOnlySnapshot && (
                                <>
                                  <button
                                    type="button"
                                    disabled={idx === 0}
                                    onClick={() => handleMoveSlide(idx, idx - 1)}
                                    aria-label={`Move slide ${idx + 1} up`}
                                    className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg)] disabled:opacity-30"
                                  >
                                    <ArrowUp size={16} strokeWidth={1.75} />
                                  </button>
                                  <button
                                    type="button"
                                    disabled={idx === content.slides.length - 1}
                                    onClick={() => handleMoveSlide(idx, idx + 1)}
                                    aria-label={`Move slide ${idx + 1} down`}
                                    className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg)] disabled:opacity-30"
                                  >
                                    <ArrowDown size={16} strokeWidth={1.75} />
                                  </button>
                                  {content.slides.length > 1 && (
                                    <button
                                      type="button"
                                      onClick={() => handleDeleteSlide(slide)}
                                      aria-label={`Delete slide ${idx + 1}`}
                                      className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--error-soft)] hover:text-[var(--error)]"
                                    >
                                      <Trash2 size={16} strokeWidth={1.75} />
                                    </button>
                                  )}
                                </>
                              )}
                            </div>
                          </div>

                          <div className="mt-4 space-y-4">
                            <div>
                              <label
                                htmlFor={`slide-title-${idx}`}
                                className="block text-xs font-medium text-[var(--text-muted)]"
                              >
                                Slide Title
                              </label>
                              <input
                                id={`slide-title-${idx}`}
                                type="text"
                                disabled={isReadOnlySnapshot}
                                value={slide.title}
                                onChange={(e) => updateSlideLocal(idx, { title: e.target.value })}
                                className="app-input mt-1 px-3 py-2 text-sm font-medium"
                              />
                            </div>

                            <div>
                              <label
                                htmlFor={`slide-points-${idx}`}
                                className="block text-xs font-medium text-[var(--text-muted)]"
                              >
                                Bullet Points (one per line)
                              </label>
                              <textarea
                                id={`slide-points-${idx}`}
                                rows={3}
                                disabled={isReadOnlySnapshot}
                                value={(slide.key_points || []).join('\n')}
                                onChange={(e) =>
                                  updateSlideLocal(idx, {
                                    key_points: e.target.value.split('\n').filter((line) => line.trim() !== ''),
                                  })
                                }
                                className="app-input mt-1 px-3 py-2 text-sm"
                              />
                            </div>

                            <div>
                              <label
                                htmlFor={`slide-explanation-${idx}`}
                                className="block text-xs font-medium text-[var(--text-muted)]"
                              >
                                Detailed Explanation
                              </label>
                              <textarea
                                id={`slide-explanation-${idx}`}
                                rows={2}
                                disabled={isReadOnlySnapshot}
                                value={slide.explanation || ''}
                                onChange={(e) => updateSlideLocal(idx, { explanation: e.target.value })}
                                className="app-input mt-1 px-3 py-2 text-xs leading-relaxed"
                              />
                            </div>

                            <div>
                              <label
                                htmlFor={`slide-visual-${idx}`}
                                className="block text-xs font-medium text-[var(--text-muted)]"
                              >
                                Visual Description / Suggestion
                              </label>
                              <input
                                id={`slide-visual-${idx}`}
                                type="text"
                                disabled={isReadOnlySnapshot}
                                value={slide.visual_brief || ''}
                                onChange={(e) => updateSlideLocal(idx, { visual_brief: e.target.value })}
                                className="app-input mt-1 px-3 py-2 text-xs"
                              />
                            </div>

                            <div>
                              <label
                                htmlFor={`slide-narration-${idx}`}
                                className="block text-xs font-medium text-[var(--text-muted)]"
                              >
                                Slide Narration Script
                              </label>
                              <textarea
                                id={`slide-narration-${idx}`}
                                rows={3}
                                disabled={isReadOnlySnapshot}
                                value={slide.narration_text}
                                onChange={(e) => updateSlideLocal(idx, { narration_text: e.target.value })}
                                className="app-input mt-1 px-3 py-2 text-sm leading-relaxed"
                              />
                            </div>
                          </div>
                        </article>
                      ))}

                      {!isReadOnlySnapshot && (
                        <button
                          type="button"
                          disabled={saving}
                          onClick={handleAddSlide}
                          className="btn-secondary w-full border-dashed py-3 text-sm"
                        >
                          <Plus size={16} strokeWidth={1.75} />
                          Add New Slide
                        </button>
                      )}
                    </>
                  )}

                  {/* TAB 2: DEDICATED NARRATION SCRIPT REVIEW */}
                  {activeTab === 'narration' && (
                    <div className="space-y-4">
                      <div className="app-card p-5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <h2 className="text-base font-semibold text-[var(--text)]">
                              Slide-by-Slide Narration Script Review
                            </h2>
                            <p className="text-xs text-[var(--text-muted)]">
                              Scripts remain text-only until approved. Voice synthesis runs on Step 5.
                            </p>
                          </div>
                          <span className="rounded-full bg-[var(--accent-soft)] px-3 py-1 text-xs font-medium text-[var(--accent)]">
                            Total Estimated: {formatDuration(estimatedTotalSeconds)}
                          </span>
                        </div>
                      </div>

                      {content.slides.map((slide, idx) => {
                        const words = countWords(slide.narration_text);
                        const secs = estimateSecondsFromText(slide.narration_text);
                        const isEmpty = words === 0;
                        const isTooLong = secs > 180;
                        return (
                          <div key={`${slide.slide_id}-nar-${idx}`} className="app-card p-5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div>
                                <span className="text-xs font-semibold text-[var(--accent)]">
                                  Slide {idx + 1}
                                </span>
                                <h3 className="text-sm font-semibold text-[var(--text)]">{slide.title}</h3>
                              </div>
                              <div className="flex items-center gap-2 text-xs">
                                <span className="rounded-full bg-[var(--surface-muted)] px-2.5 py-0.5 text-[var(--text-muted)]">
                                  {words} words
                                </span>
                                <span
                                  className={`rounded-full px-2.5 py-0.5 font-medium ${
                                    isEmpty || isTooLong
                                      ? 'bg-[var(--warning-soft)] text-[var(--warning)]'
                                      : 'bg-[var(--success-soft)] text-[var(--success)]'
                                  }`}
                                >
                                  ~{formatDuration(secs)}
                                </span>
                              </div>
                            </div>

                            <textarea
                              aria-label={`Narration script for slide ${idx + 1}`}
                              rows={4}
                              disabled={isReadOnlySnapshot}
                              value={slide.narration_text}
                              onChange={(e) => updateSlideLocal(idx, { narration_text: e.target.value })}
                              className="app-input mt-3 px-3 py-2 text-sm leading-relaxed"
                            />

                            {isEmpty && (
                              <p className="mt-1.5 text-xs text-[var(--error)]">
                                Narration script cannot be empty before approval.
                              </p>
                            )}
                            {isTooLong && (
                              <p className="mt-1.5 text-xs text-[var(--warning)]">
                                This slide&apos;s narration is longer than 3 minutes; consider splitting into two slides.
                              </p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {/* TAB 3: FULL PRESENTATION PREVIEW */}
                  {activeTab === 'preview' && currentPreviewSlide && (
                    <div className="space-y-5">
                      <div className="app-card p-6">
                        <div className="flex items-center justify-between gap-2 pb-4">
                          <div>
                            <h2 className="text-base font-semibold text-[var(--text)]">{content.title}</h2>
                            <p className="text-xs text-[var(--text-muted)]">
                              Slide {previewSlideIdx + 1} of {content.slides.length} • Total est.{' '}
                              {formatDuration(estimatedTotalSeconds)}
                            </p>
                          </div>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              disabled={previewSlideIdx === 0}
                              onClick={() => setPreviewSlideIdx((i) => Math.max(0, i - 1))}
                              className="btn-secondary p-2"
                              aria-label="Previous slide"
                            >
                              <ChevronLeft size={16} strokeWidth={1.75} />
                            </button>
                            <button
                              type="button"
                              disabled={previewSlideIdx >= content.slides.length - 1}
                              onClick={() =>
                                setPreviewSlideIdx((i) => Math.min(content.slides.length - 1, i + 1))
                              }
                              className="btn-secondary p-2"
                              aria-label="Next slide"
                            >
                              <ChevronRight size={16} strokeWidth={1.75} />
                            </button>
                          </div>
                        </div>

                        {/* Clean Flat 16:9 Slide Canvas */}
                        <div className="rounded-[var(--radius-card)] border border-[var(--border)] bg-[var(--bg)] p-6">
                          <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide text-[var(--accent)]">
                            <span>{currentPreviewSlide.layout}</span>
                            <span>
                              Slide {previewSlideIdx + 1} / {content.slides.length}
                            </span>
                          </div>
                          <h3 className="mt-3 text-xl font-semibold text-[var(--text)]">
                            {currentPreviewSlide.title}
                          </h3>
                          <ul className="mt-4 space-y-2 text-sm text-[var(--text)]">
                            {(currentPreviewSlide.key_points || []).map((pt, i) => (
                              <li key={`${pt}-${i}`} className="flex items-start gap-2">
                                <CheckCircle2
                                  size={16}
                                  strokeWidth={1.75}
                                  className="mt-0.5 shrink-0 text-[var(--success)]"
                                />
                                <span>{pt}</span>
                              </li>
                            ))}
                          </ul>
                          {currentPreviewSlide.visual_brief && (
                            <div className="mt-5 flex items-center gap-2 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-xs text-[var(--text-muted)]">
                              <Image size={16} strokeWidth={1.75} className="shrink-0 text-[var(--accent)]" />
                              <span>Visual: {currentPreviewSlide.visual_brief}</span>
                            </div>
                          )}
                        </div>

                        <div className="mt-4 space-y-3 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-4 text-sm">
                          <div>
                            <p className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                              Detailed Explanation
                            </p>
                            <p className="mt-1 text-xs leading-relaxed text-[var(--text)]">
                              {currentPreviewSlide.explanation}
                            </p>
                          </div>
                          <div className="border-t border-[var(--border)] pt-3">
                            <p className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                              Narration Script (~{estimateSecondsFromText(currentPreviewSlide.narration_text)}s)
                            </p>
                            <p className="mt-1 text-sm italic leading-relaxed text-[var(--text)]">
                              &ldquo;{currentPreviewSlide.narration_text}&rdquo;
                            </p>
                          </div>
                        </div>

                        {/* Slide Strip Navigation */}
                        <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                          {content.slides.map((s, i) => (
                            <button
                              key={`${s.slide_id}-nav-${i}`}
                              type="button"
                              onClick={() => setPreviewSlideIdx(i)}
                              className={`shrink-0 rounded-[var(--radius-control)] border px-3 py-2 text-left text-xs transition-colors duration-150 ${
                                i === previewSlideIdx
                                  ? 'border-[var(--accent)] bg-[var(--accent-soft)] font-medium text-[var(--accent)]'
                                  : 'border-[var(--border)] bg-[var(--surface)] hover:border-[var(--accent)]'
                              }`}
                            >
                              <p className="text-[11px] text-[var(--text-muted)]">#{i + 1}</p>
                              <p className="max-w-36 truncate text-[var(--text)]">{s.title}</p>
                            </button>
                          ))}
                        </div>
                      </div>

                      {/* Overall Summary */}
                      <div className="app-card p-5">
                        <h3 className="text-sm font-semibold text-[var(--text)]">Overall Presentation Summary</h3>
                        <p className="mt-1 text-xs text-[var(--text-muted)]">
                          Topic: {content.topic} • Audience: {content.target_audience} • Style: {content.style}
                        </p>
                        {(content.learning_objectives || []).length > 0 && (
                          <ul className="mt-3 space-y-1.5 text-xs text-[var(--text)]">
                            {content.learning_objectives.map((obj) => (
                              <li key={obj} className="flex items-start gap-2">
                                <CheckCircle2
                                  size={14}
                                  strokeWidth={1.75}
                                  className="mt-0.5 shrink-0 text-[var(--accent)]"
                                />
                                <span>{obj}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  )}
                </div>

                {/* Right Sidebar: Version History, Sources, Regenerate */}
                <aside className="space-y-5">
                  <div className="app-card p-5">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-sm font-semibold text-[var(--text)]">
                        <History size={16} strokeWidth={1.75} className="text-[var(--accent)]" />
                        Draft Versions ({versions.length})
                      </div>
                      <button
                        type="button"
                        disabled={Boolean(isGenerating)}
                        onClick={() => handleGenerateOrRegenerate(true)}
                        className="inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline"
                      >
                        <RefreshCw size={12} strokeWidth={1.75} />
                        Regenerate
                      </button>
                    </div>
                    <ul className="mt-3 space-y-2">
                      {versions.map((ver) => (
                        <li
                          key={ver.version}
                          className={`flex items-center justify-between gap-2 rounded-[var(--radius-control)] border p-2.5 text-xs ${
                            (inspectingVersion || draft.version) === ver.version
                              ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                              : 'border-[var(--border)] bg-[var(--bg)]'
                          }`}
                        >
                          <div>
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-[var(--text)]">v{ver.version}</span>
                              {ver.is_active && (
                                <span className="rounded-full bg-[var(--surface)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent)]">
                                  Active
                                </span>
                              )}
                              {ver.is_approved_snapshot && (
                                <span className="rounded-full bg-[var(--success-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--success)]">
                                  Approved
                                </span>
                              )}
                            </div>
                            <p className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                              {ver.slide_count} slides • ~{formatDuration(ver.estimated_total_seconds)}
                            </p>
                          </div>

                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => refreshAll(ver.is_active ? null : ver.version)}
                              className="btn-secondary px-2.5 py-1 text-xs"
                            >
                              View
                            </button>
                            {!ver.is_active && (
                              <button
                                type="button"
                                disabled={saving}
                                onClick={() => handleRestoreVersion(ver.version)}
                                className="btn-primary px-2.5 py-1 text-xs"
                              >
                                Restore
                              </button>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="app-card p-5">
                    <div className="flex items-center gap-2 text-sm font-semibold text-[var(--text)]">
                      <BookOpen size={16} strokeWidth={1.75} className="text-[var(--accent)]" />
                      Research Sources ({(content.sources || []).length})
                    </div>
                    {(content.sources || []).length === 0 ? (
                      <p className="mt-3 text-xs text-[var(--text-muted)]">
                        No external sources attached to this draft.
                      </p>
                    ) : (
                      <ul className="mt-3 space-y-3">
                        {content.sources.map((src) => (
                          <li
                            key={src.source_id}
                            className="rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-3 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="rounded-full bg-[var(--accent-soft)] px-2 py-0.5 text-[11px] font-semibold text-[var(--accent)]">
                                {src.source_id}
                              </span>
                              <span className="text-[11px] text-[var(--text-muted)]">{src.publisher}</span>
                            </div>
                            <p className="mt-1.5 font-medium text-[var(--text)]">{src.title}</p>
                            {src.snippet && (
                              <p className="mt-1 line-clamp-3 text-[11px] text-[var(--text-muted)]">
                                {src.snippet}
                              </p>
                            )}
                            <a
                              href={src.url}
                              target="_blank"
                              rel="noreferrer"
                              className="mt-1.5 inline-flex items-center gap-1 break-all font-medium text-[var(--accent)] hover:underline"
                            >
                              {src.url}
                              <ExternalLink size={12} strokeWidth={1.75} className="shrink-0" />
                            </a>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {!canProceedToVoice && (
                    <div className="app-card border-l-4 border-l-[var(--accent)] p-4 text-xs text-[var(--text)]">
                      <div className="flex items-center gap-1.5 font-semibold text-[var(--accent)]">
                        <AlertCircle size={16} strokeWidth={1.75} />
                        Approval Required for Voice Synthesis
                      </div>
                      <p className="mt-1 leading-relaxed text-[var(--text-muted)]">
                        Click <strong>Approve Presentation</strong> above to lock the active draft version before
                        voice cloning can run.
                      </p>
                    </div>
                  )}
                </aside>
              </div>
            </>
          )}
        </div>
      )}
    </AppShell>
  );
}
