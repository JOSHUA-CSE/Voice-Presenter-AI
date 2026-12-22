import {
  Activity,
  AlertCircle,
  ArrowRight,
  Download,
  Info,
  Loader2,
  Play,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Volume2,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ProjectStepper } from '../../components/ProjectStepper';
import { ErrorBanner, LoadingState } from '../../components/States';
import { StatusBadge } from '../../components/StatusBadge';
import { StudioAudioPlayer, StudioToast } from '../../components/StudioPrimitives';
import { VoiceNoticeBanner } from '../../components/VoiceNoticeBanner';
import { jobsService, projectsService, voiceService } from '../../services';

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) return '—';
  const total = Math.max(0, Math.round(Number(seconds)));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return mins > 0 ? `${mins}m ${secs}s` : `${secs}s`;
}

function formatBytes(bytes) {
  if (!bytes) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function VoicePreviewPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [voiceProfile, setVoiceProfile] = useState(null);
  const [existingProfiles, setExistingProfiles] = useState([]);
  const [switchingProfile, setSwitchingProfile] = useState(false);
  const [f5Status, setF5Status] = useState(null);
  const [checkingConnection, setCheckingConnection] = useState(false);
  const [narrationsState, setNarrationsState] = useState(null);
  const [narrationJob, setNarrationJob] = useState(null);

  const [referenceText, setReferenceText] = useState('');
  const [savingRefText, setSavingRefText] = useState(false);

  const [loading, setLoading] = useState(true);
  const [startingNarration, setStartingNarration] = useState(false);
  const [startingVideo, setStartingVideo] = useState(false);
  const [busyNarrationId, setBusyNarrationId] = useState('');
  const [audioUrls, setAudioUrls] = useState({});
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const audioUrlsRef = useRef({});

  useEffect(() => {
    audioUrlsRef.current = audioUrls;
  }, [audioUrls]);

  useEffect(() => {
    return () => {
      Object.values(audioUrlsRef.current).forEach((url) => {
        if (url) URL.revokeObjectURL(url);
      });
    };
  }, []);

  const loadWorkspace = useCallback(async () => {
    const [proj, profileRes, profilesList, narRes, latestJobRes, statusRes] = await Promise.all([
      projectsService.get(projectId),
      voiceService.getVoiceProfileStatus(projectId).catch(() => null),
      voiceService.listProfiles().catch(() => []),
      voiceService.listNarrations(projectId).catch(() => null),
      voiceService.getLatestNarrationJob(projectId).catch(() => ({ job: null })),
      voiceService.getF5TtsStatus(projectId).catch(() => null),
    ]);
    setProject(proj);
    setVoiceProfile(profileRes);
    setExistingProfiles(Array.isArray(profilesList) ? profilesList : []);
    setNarrationsState(narRes);
    setNarrationJob(latestJobRes?.job || null);
    if (statusRes) {
      setF5Status(statusRes);
    }
    if (typeof profileRes?.reference_text === 'string') {
      setReferenceText(profileRes.reference_text);
    }
    return { proj, narRes };
  }, [projectId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      projectsService.get(projectId),
      voiceService.getVoiceProfileStatus(projectId).catch(() => null),
      voiceService.listProfiles().catch(() => []),
      voiceService.listNarrations(projectId).catch(() => null),
      voiceService.getLatestNarrationJob(projectId).catch(() => ({ job: null })),
      voiceService.getF5TtsStatus(projectId).catch(() => null),
    ])
      .then(([proj, profileRes, profilesList, narRes, latestJobRes, statusRes]) => {
        if (!active) return;
        setProject(proj);
        setVoiceProfile(profileRes);
        setExistingProfiles(Array.isArray(profilesList) ? profilesList : []);
        setNarrationsState(narRes);
        setNarrationJob(latestJobRes?.job || null);
        setF5Status(statusRes);
        if (typeof profileRes?.reference_text === 'string') {
          setReferenceText(profileRes.reference_text);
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

  const isJobRunning = Boolean(
    narrationJob && ['QUEUED', 'GENERATING_VOICE'].includes(narrationJob.state),
  );

  useEffect(() => {
    if (!isJobRunning || !narrationJob?.id) return undefined;

    const timer = setInterval(async () => {
      try {
        const updated = await jobsService.getJob(narrationJob.id);
        setNarrationJob(updated);
        const latestNarrations = await voiceService.listNarrations(projectId).catch(() => null);
        if (latestNarrations) setNarrationsState(latestNarrations);

        if (['COMPLETED', 'FAILED', 'CANCELLED'].includes(updated.state)) {
          clearInterval(timer);
          await loadWorkspace();
          if (updated.state === 'COMPLETED') {
            setNotice('F5-TTS narration audio generated and saved to private media storage.');
          } else if (updated.state === 'FAILED') {
            setError(updated.error_message || 'F5-TTS narration generation failed.');
          }
        }
      } catch (err) {
        clearInterval(timer);
        setError(err.message);
      }
    }, 1200);

    return () => clearInterval(timer);
  }, [isJobRunning, narrationJob?.id, projectId, loadWorkspace]);

  const handleCheckConnection = async () => {
    setError('');
    setNotice('');
    setCheckingConnection(true);
    try {
      const statusRes = await voiceService.getF5TtsStatus(projectId);
      setF5Status(statusRes);
      if (statusRes.connected) {
        setNotice('Hugging Face ZeroGPU F5-TTS Space is reachable and verified.');
      } else {
        setError(statusRes.message || 'Hugging Face ZeroGPU F5-TTS Space is currently unreachable.');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setCheckingConnection(false);
    }
  };

  const handleSaveReferenceText = async () => {
    setError('');
    setNotice('');
    if (!referenceText.trim()) {
      setError('Reference transcript cannot be empty for F5-TTS voice cloning.');
      return;
    }
    setSavingRefText(true);
    try {
      const updated = await voiceService.updateVoiceReferenceText(projectId, referenceText.trim());
      setVoiceProfile(updated);
      setReferenceText(updated.reference_text || referenceText.trim());
      setNotice('Reference transcript saved.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingRefText(false);
    }
  };

  const handleSelectProfile = async (selectedProfileId) => {
    if (!selectedProfileId || selectedProfileId === voiceProfile?.id) return;
    setError('');
    setNotice('');
    setSwitchingProfile(true);
    try {
      const updated = await voiceService.selectExistingReference(projectId, {
        voiceProfileId: selectedProfileId,
        consentConfirmed: true,
      });
      setVoiceProfile(updated);
      setReferenceText(updated.reference_text || '');
      await loadWorkspace();
      setNotice('Switched project voice reference to your selected authorized recording.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSwitchingProfile(false);
    }
  };

  const handleGenerateNarrations = async (slideId = null) => {
    setError('');
    setNotice('');
    const trimmedRefText = referenceText.trim();
    if (!trimmedRefText) {
      setError('Please enter and confirm the matching reference transcript for your uploaded voice recording first.');
      return;
    }
    setStartingNarration(true);
    try {
      if (slideId) {
        setAudioUrls((prev) => {
          if (prev[slideId]) URL.revokeObjectURL(prev[slideId]);
          const next = { ...prev };
          delete next[slideId];
          return next;
        });
      }
      const job = await voiceService.generateNarration(projectId, {
        slideId,
        voiceProfileId: voiceProfile?.id || null,
        referenceText: trimmedRefText,
      });
      setNarrationJob(job);
      await loadWorkspace();
      if (job.state === 'COMPLETED') {
        setNotice(
          slideId
            ? 'Slide narration regenerated cleanly via Hugging Face F5-TTS.'
            : 'All slide narration WAV files generated and saved to private storage.',
        );
      } else if (job.state === 'FAILED') {
        setError(job.error_message || 'F5-TTS narration generation failed.');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setStartingNarration(false);
    }
  };

  const handlePlayAudio = async (narration) => {
    setError('');
    setBusyNarrationId(narration.id);
    try {
      const url = await voiceService.fetchNarrationAudioObjectUrl(narration.id);
      setAudioUrls((prev) => {
        if (prev[narration.id]) URL.revokeObjectURL(prev[narration.id]);
        return { ...prev, [narration.id]: url };
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyNarrationId('');
    }
  };

  const handleDownloadAudio = async (narration) => {
    setError('');
    setBusyNarrationId(narration.id);
    try {
      await voiceService.downloadNarrationAudio(
        narration.id,
        `slide_${String(narration.slide_order).padStart(2, '0')}_${narration.slide_key}.wav`,
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyNarrationId('');
    }
  };

  const handleDeleteLocalAudio = async (narration) => {
    setError('');
    setNotice('');
    setBusyNarrationId(narration.id);
    try {
      await voiceService.deleteNarrationAudio(narration.id);
      setAudioUrls((prev) => {
        if (prev[narration.id]) URL.revokeObjectURL(prev[narration.id]);
        const next = { ...prev };
        delete next[narration.id];
        return next;
      });
      await loadWorkspace();
      setNotice(`Deleted local narration audio for Slide ${narration.slide_order}.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyNarrationId('');
    }
  };

  const handleCreateFinalVideo = async () => {
    setError('');
    setStartingVideo(true);
    try {
      await jobsService.generateOutput(projectId);
      navigate(`/projects/${projectId}/progress`);
    } catch (err) {
      setError(err.message);
      setStartingVideo(false);
    }
  };

  const hasVoiceReference = Boolean(voiceProfile);
  const hasBaseConsent = Boolean(voiceProfile?.consent?.consent_confirmed);
  const hasReferenceTranscript = Boolean(referenceText.trim());
  const isScriptApproved = Boolean(
    narrationsState?.is_script_approved || project?.approval_status === 'APPROVED',
  );
  const narrations = narrationsState?.narrations || [];
  const isConnected = Boolean(f5Status?.connected);
  const canGenerateNarrations =
    isScriptApproved &&
    hasVoiceReference &&
    hasBaseConsent &&
    hasReferenceTranscript &&
    isConnected &&
    !isJobRunning &&
    !startingNarration;

  return (
    <AppShell
      title={project ? `${project.title} — F5-TTS Voice Studio` : 'F5-TTS Voice Studio'}
      subtitle="Synthesize private per-slide WAV narration directly through Django using Hugging Face ZeroGPU F5-TTS"
    >
      <ProjectStepper projectId={projectId} currentStep="preview" project={project} />

      {loading ? (
        <LoadingState title="Loading F5-TTS voice studio..." />
      ) : (
        <div className="mx-auto max-w-5xl space-y-6">
          <VoiceNoticeBanner compact />
          <ErrorBanner message={error} onDismiss={() => setError('')} />
          <StudioToast tone="success" message={notice} onDismiss={() => setNotice('')} />

          {!isScriptApproved && (
            <div className="app-card flex items-start gap-3 border-l-4 border-l-[var(--warning)] p-4 text-sm">
              <AlertCircle size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-[var(--warning)]" />
              <div>
                <p className="font-semibold text-[var(--text)]">Presentation Script Not Approved</p>
                <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                  Narration synthesis runs strictly on approved presentation scripts. Review and approve your draft in{' '}
                  <button
                    type="button"
                    onClick={() => navigate(`/projects/${projectId}/content-review`)}
                    className="font-semibold text-[var(--accent)] underline"
                  >
                    Script Review &amp; Approval
                  </button>
                  .
                </p>
              </div>
            </div>
          )}

          {/* Step 1: Hugging Face ZeroGPU F5-TTS Connection & Private Voice Reference */}
          <section className="app-card space-y-5 p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="flex items-center gap-2 text-lg font-semibold text-[var(--text)]">
                  <Activity size={18} strokeWidth={1.75} className="text-[var(--accent)]" />
                  Step 1 — Hugging Face F5-TTS Connection &amp; Private Reference Check
                </h2>
                <p className="mt-1 text-sm text-[var(--text-muted)]">
                  Django communicates with the Hugging Face ZeroGPU F5-TTS Space via{' '}
                  <code className="text-xs">gradio_client</code>.
                </p>
              </div>
              <button
                type="button"
                disabled={checkingConnection}
                onClick={handleCheckConnection}
                className="btn-secondary px-3.5 py-2 text-xs"
              >
                {checkingConnection ? (
                  <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />
                ) : (
                  <RefreshCw size={14} strokeWidth={1.75} />
                )}
                Check F5-TTS Connection
              </button>
            </div>

            <div className="rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  {isConnected ? (
                    <Wifi size={18} strokeWidth={1.75} className="text-[var(--success)]" />
                  ) : (
                    <WifiOff size={18} strokeWidth={1.75} className="text-[var(--error)]" />
                  )}
                  <div>
                    <p className="text-sm font-semibold text-[var(--text)]">
                      F5-TTS ZeroGPU Status:{' '}
                      <span className={isConnected ? 'text-[var(--success)]' : 'text-[var(--error)]'}>
                        {f5Status?.status || 'UNKNOWN'}
                      </span>
                    </p>
                    <p className="text-xs text-[var(--text-muted)]">
                      {f5Status?.message || 'Click Check F5-TTS Connection to verify the Hugging Face Space.'}
                    </p>
                  </div>
                </div>
                <span className="rounded-full bg-[var(--accent-soft)] px-2.5 py-1 text-xs font-medium text-[var(--accent)]">
                  Timeout: {f5Status?.timeout_seconds || 180}s • Max Concurrent: {f5Status?.max_concurrency || 2}
                </span>
              </div>

              {f5Status?.contract && (
                <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-3 text-xs text-[var(--text-muted)]">
                  <span className="flex items-center gap-1 font-medium text-[var(--text)]">
                    <Info size={14} strokeWidth={1.75} className="text-[var(--accent)]" />
                    Discovered Contract:
                  </span>
                  <code className="rounded bg-[var(--surface)] px-2 py-0.5 text-xs text-[var(--text)]">
                    {f5Status.contract.method} {f5Status.contract.endpoint}
                  </code>
                  <span>
                    Fields: <code className="text-xs">{(f5Status.contract.request_fields || []).join(', ')}</code>
                  </span>
                  <span>
                    Output: <code className="text-xs">{f5Status.contract.response_mime_type}</code>
                  </span>
                  <span className="font-medium text-[var(--success)]">
                    (Forwards your selected private voice recording &amp; transcript per request)
                  </span>
                </div>
              )}
            </div>

            {!hasVoiceReference ? (
              <div className="app-card border-l-4 border-l-[var(--warning)] p-4 text-xs text-[var(--text)]">
                No uploaded voice reference found for this project.{' '}
                <button
                  type="button"
                  onClick={() => navigate(`/projects/${projectId}/voice-upload`)}
                  className="font-semibold text-[var(--accent)] underline"
                >
                  Upload private MP3/WAV reference with consent
                </button>{' '}
                before generating narration.
              </div>
            ) : (
              <div className="space-y-4 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--surface)] p-4">
                {!hasBaseConsent && (
                  <div className="rounded-[var(--radius-control)] border-l-4 border-l-[var(--error)] bg-[var(--error-soft)] px-4 py-3 text-xs text-[var(--error)]">
                    Explicit voice consent record is missing. Re-upload your voice reference with consent first.
                  </div>
                )}

                <div className="grid gap-3 text-xs sm:grid-cols-3">
                  <div>
                    <span className="text-[var(--text-muted)]">Private Reference Format</span>
                    <p className="mt-0.5 font-semibold text-[var(--text)]">
                      {voiceProfile.mime_type} ({formatDuration(voiceProfile.duration_seconds)})
                    </p>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">Consent Authorization</span>
                    <p className="mt-0.5 flex items-center gap-1 font-semibold text-[var(--success)]">
                      <ShieldCheck size={14} strokeWidth={1.75} />
                      {voiceProfile.consent?.authorization_type || 'verified'}
                    </p>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">Active Voice Reference</span>
                    {existingProfiles.length > 1 ? (
                      <select
                        aria-label="Select Authorized Voice Reference"
                        disabled={switchingProfile || isJobRunning}
                        value={voiceProfile.id}
                        onChange={(e) => handleSelectProfile(e.target.value)}
                        className="app-input mt-0.5 px-2.5 py-1 text-xs font-medium"
                      >
                        {existingProfiles.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.project_title || 'Voice Reference'} ({formatDuration(p.duration_seconds)})
                          </option>
                        ))}
                      </select>
                    ) : (
                      <p className="mt-0.5 font-semibold text-[var(--text)]">
                        Project Voice Recording{' '}
                        <button
                          type="button"
                          onClick={() => navigate(`/projects/${projectId}/voice-upload`)}
                          className="ml-1 font-medium text-[var(--accent)] underline"
                        >
                          Change
                        </button>
                      </p>
                    )}
                  </div>
                </div>

                <div className="space-y-2 border-t border-[var(--border)] pt-3">
                  <label htmlFor="f5-reference-text" className="block text-xs font-medium text-[var(--text)]">
                    Reference Transcript (Required — exact words spoken in your uploaded voice recording; never auto-transcribed)
                  </label>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <input
                      id="f5-reference-text"
                      type="text"
                      value={referenceText}
                      onChange={(e) => setReferenceText(e.target.value)}
                      placeholder="Enter the exact transcript matching your uploaded reference audio"
                      className="app-input flex-1 px-3 py-2 text-xs"
                    />
                    <button
                      type="button"
                      disabled={savingRefText}
                      onClick={handleSaveReferenceText}
                      className="btn-secondary px-3.5 py-2 text-xs"
                    >
                      {savingRefText ? 'Saving...' : 'Save Transcript'}
                    </button>
                  </div>
                  {!hasReferenceTranscript && (
                    <p className="text-xs text-[var(--warning)]">
                      Enter the transcript matching your reference voice recording to enable F5-TTS speech generation.
                    </p>
                  )}
                </div>
              </div>
            )}
          </section>

          {/* Step 2: Per-Slide Approved Narration Generation & WAV Player */}
          <section className="app-card p-6">
            <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border)] pb-4">
              <div>
                <h2 className="flex items-center gap-2 text-lg font-semibold text-[var(--text)]">
                  <Volume2 size={18} strokeWidth={1.75} className="text-[var(--accent)]" />
                  Step 2 — Slide-by-Slide F5-TTS Narration Generation
                </h2>
                <p className="mt-1 text-sm text-[var(--text-muted)]">
                  Synthesizes one private WAV track per slide from approved draft v
                  {narrationsState?.version || project?.active_draft_version || 1} ({narrationsState?.ready_count || 0}
                  /{narrationsState?.total_slides || 0} ready).
                </p>
              </div>
              <button
                type="button"
                disabled={!canGenerateNarrations}
                onClick={() => handleGenerateNarrations(null)}
                className="btn-primary px-4 py-2.5 text-sm"
              >
                {startingNarration || isJobRunning ? (
                  <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
                ) : narrationJob?.state === 'FAILED' ? (
                  <RefreshCw size={16} strokeWidth={1.75} />
                ) : (
                  <Play size={16} strokeWidth={1.75} />
                )}
                {narrationJob?.state === 'FAILED'
                  ? 'Retry Narration Generation'
                  : (narrationsState?.ready_count || 0) > 0
                    ? 'Regenerate All Slide Narrations'
                    : 'Generate Approved Narrations'}
              </button>
            </div>

            {narrationJob && (
              <div className="mt-4 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2 font-medium text-[var(--text)]">
                    {isJobRunning && (
                      <Loader2 size={16} strokeWidth={1.75} className="animate-spin text-[var(--accent)]" />
                    )}
                    <span>{narrationJob.progress_stage || 'F5-TTS generation status'}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-[var(--text-muted)]">
                      {narrationJob.progress_completed}/{narrationJob.progress_total} slides
                    </span>
                    <StatusBadge status={narrationJob.state} />
                  </div>
                </div>
                {narrationJob.progress_total > 0 && (
                  <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-[var(--border)]">
                    <div
                      className="h-full bg-[var(--accent)] transition-all"
                      style={{
                        width: `${Math.min(100, Math.round((narrationJob.progress_completed / narrationJob.progress_total) * 100))}%`,
                      }}
                    />
                  </div>
                )}
              </div>
            )}

            <div className="mt-5 space-y-4">
              {narrations.length === 0 ? (
                <p className="text-sm text-[var(--text-muted)]">
                  No presentation slides found yet. Generate and approve a script in Content Review first.
                </p>
              ) : (
                narrations.map((item) => {
                  const isBusy = busyNarrationId === item.id;
                  const loadedUrl = audioUrls[item.id];
                  return (
                    <div
                      key={item.id}
                      className="rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="rounded-full bg-[var(--surface)] px-2.5 py-0.5 text-xs font-medium text-[var(--text)]">
                              Slide {item.slide_order}
                            </span>
                            <h3 className="text-sm font-semibold text-[var(--text)]">{item.slide_title}</h3>
                            {item.audio_voice_source && (
                              <span className="rounded-full bg-[var(--accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--accent)]">
                                {item.audio_voice_label || 'F5-TTS Voice Cloning'}
                              </span>
                            )}
                          </div>
                          <p className="mt-2 text-xs leading-relaxed text-[var(--text-muted)]">
                            <span className="mr-1.5 font-medium text-[var(--text)]">Target Text:</span>
                            {item.narration_text}
                          </p>
                        </div>
                        <StatusBadge status={item.audio_status} />
                      </div>

                      <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-[var(--text-muted)]">
                        <span>Est. Duration: {formatDuration(item.estimated_duration_seconds)}</span>
                        <span>Actual Audio: {formatDuration(item.actual_audio_duration_seconds)}</span>
                        {item.audio_file_size_bytes && (
                          <span>Size: {formatBytes(item.audio_file_size_bytes)}</span>
                        )}
                      </div>

                      {item.audio_error_message && (
                        <div className="mt-2 rounded-[var(--radius-control)] border-l-4 border-l-[var(--error)] bg-[var(--error-soft)] px-3 py-2 text-xs text-[var(--error)]">
                          {item.audio_error_message}
                        </div>
                      )}

                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        {item.has_audio && (
                          <>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => handlePlayAudio(item)}
                              className="btn-primary px-3 py-1.5 text-xs"
                            >
                              {isBusy ? (
                                <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />
                              ) : (
                                <Play size={14} strokeWidth={1.75} />
                              )}
                              {loadedUrl ? 'Reload WAV' : 'Play WAV'}
                            </button>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => handleDownloadAudio(item)}
                              className="btn-secondary px-3 py-1.5 text-xs"
                            >
                              <Download size={14} strokeWidth={1.75} />
                              Download WAV
                            </button>
                            <button
                              type="button"
                              disabled={isBusy || isJobRunning}
                              onClick={() => handleDeleteLocalAudio(item)}
                              className="btn-danger px-3 py-1.5 text-xs"
                            >
                              <Trash2 size={14} strokeWidth={1.75} />
                              Delete Audio
                            </button>
                          </>
                        )}
                        <button
                          type="button"
                          disabled={
                            !isScriptApproved ||
                            !hasVoiceReference ||
                            !hasBaseConsent ||
                            !hasReferenceTranscript ||
                            !isConnected ||
                            isJobRunning ||
                            startingNarration
                          }
                          onClick={() => handleGenerateNarrations(item.slide_id)}
                          className="btn-secondary px-3 py-1.5 text-xs text-[var(--accent)]"
                        >
                          <RefreshCw size={14} strokeWidth={1.75} />
                          {item.has_audio ? 'Regenerate Slide' : 'Synthesize Slide'}
                        </button>
                      </div>

                      {loadedUrl && (
                        <div className="mt-3">
                          <StudioAudioPlayer src={loadedUrl} label={`Slide ${item.slide_order} WAV`} autoPlay />
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-4">
              <button
                type="button"
                onClick={() => navigate(`/projects/${projectId}/content-review`)}
                className="text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text)]"
              >
                ← Back to Content Review
              </button>
              <button
                type="button"
                disabled={!isScriptApproved || !hasVoiceReference || !hasBaseConsent || isJobRunning || startingVideo}
                onClick={handleCreateFinalVideo}
                className="btn-primary px-4 py-2 text-xs"
              >
                {startingVideo && <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />}
                <span>Create Narrated Video (.mp4)</span>
                <ArrowRight size={14} strokeWidth={1.75} />
              </button>
            </div>
          </section>
        </div>
      )}
    </AppShell>
  );
}
