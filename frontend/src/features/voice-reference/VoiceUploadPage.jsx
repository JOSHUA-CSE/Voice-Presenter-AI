import {
  ArrowRight,
  CheckCircle2,
  FileAudio,
  Loader2,
  Mic,
  Play,
  RotateCcw,
  Square,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ProjectStepper } from '../../components/ProjectStepper';
import { ErrorBanner, LoadingState } from '../../components/States';
import { StudioAudioPlayer } from '../../components/StudioPrimitives';
import { VoiceNoticeBanner } from '../../components/VoiceNoticeBanner';
import { projectsService, voiceService } from '../../services';
import {
  convertBlobToCappedWavFile,
  DISPLAY_MAX_SECONDS,
  GUIDED_VOICE_PROMPTS,
  MAX_RECORDING_SECONDS,
  MIN_RECORDING_SECONDS,
} from '../../utils/audioRecorder';

const BLOCKED_EXTENSIONS = [
  '.txt',
  '.md',
  '.csv',
  '.json',
  '.xml',
  '.html',
  '.js',
  '.py',
  '.exe',
  '.dll',
  '.bat',
  '.sh',
  '.pdf',
  '.doc',
  '.docx',
  '.zip',
  '.png',
  '.jpg',
  '.jpeg',
  '.gif',
  '.svg',
];
const MAX_MB = 25;

export function VoiceUploadPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [existingProfiles, setExistingProfiles] = useState([]);
  const [inputMode, setInputMode] = useState('record'); // 'record' | 'upload'
  const [selectedPromptId, setSelectedPromptId] = useState(GUIDED_VOICE_PROMPTS[0].id);
  const [referenceText, setReferenceText] = useState(GUIDED_VOICE_PROMPTS[0].text);
  const [editingPrompt, setEditingPrompt] = useState(false);

  // Recorder state
  const [isRecording, setIsRecording] = useState(false);
  const [isProcessingRecording, setIsProcessingRecording] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [recordedPreviewUrl, setRecordedPreviewUrl] = useState('');

  // Selected / recorded file ready for upload
  const [selectedFile, setSelectedFile] = useState(null);
  const [detectedDuration, setDetectedDuration] = useState(null);

  const [consentConfirmed, setConsentConfirmed] = useState(false);
  const [authorizationType, setAuthorizationType] = useState('self_owned');
  const [uploadProgress, setUploadProgress] = useState(0);
  const [playbackUrl, setPlaybackUrl] = useState('');
  const [loadingAudio, setLoadingAudio] = useState(false);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [selectingProfileId, setSelectingProfileId] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState('');
  const [validationError, setValidationError] = useState('');

  const mediaRecorderRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const recordedChunksRef = useRef([]);
  const timerIntervalRef = useRef(null);
  const autoStopTimeoutRef = useRef(null);
  const recordingStartMsRef = useRef(0);
  const recordedPreviewUrlRef = useRef('');
  const playbackUrlRef = useRef('');

  useEffect(() => {
    recordedPreviewUrlRef.current = recordedPreviewUrl;
  }, [recordedPreviewUrl]);

  useEffect(() => {
    playbackUrlRef.current = playbackUrl;
  }, [playbackUrl]);

  const cleanupMediaTracks = () => {
    if (timerIntervalRef.current) {
      clearInterval(timerIntervalRef.current);
      timerIntervalRef.current = null;
    }
    if (autoStopTimeoutRef.current) {
      clearTimeout(autoStopTimeoutRef.current);
      autoStopTimeoutRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      mediaStreamRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      cleanupMediaTracks();
      if (recordedPreviewUrlRef.current) URL.revokeObjectURL(recordedPreviewUrlRef.current);
      if (playbackUrlRef.current) URL.revokeObjectURL(playbackUrlRef.current);
    };
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([projectsService.get(projectId), voiceService.listProfiles().catch(() => [])])
      .then(([proj, profiles]) => {
        if (!active) return;
        setProject(proj);
        setExistingProfiles(Array.isArray(profiles) ? profiles : []);
        if (proj.voice_reference?.consent) {
          setConsentConfirmed(Boolean(proj.voice_reference.consent.consent_confirmed));
          setAuthorizationType(proj.voice_reference.consent.authorization_type || 'self_owned');
        }
        if (typeof proj.voice_reference?.reference_text === 'string' && proj.voice_reference.reference_text.trim()) {
          setReferenceText(proj.voice_reference.reference_text);
        }
      })
      .catch((err) => active && setError(err.message))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [projectId]);

  const handleSelectPrompt = (prompt) => {
    setSelectedPromptId(prompt.id);
    setReferenceText(prompt.text);
    setEditingPrompt(false);
    setValidationError('');
  };

  const clearRecordedClip = () => {
    if (recordedPreviewUrl) {
      URL.revokeObjectURL(recordedPreviewUrl);
      setRecordedPreviewUrl('');
    }
    setSelectedFile(null);
    setDetectedDuration(null);
    setElapsedSeconds(0);
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop();
    }
    cleanupMediaTracks();
    setIsRecording(false);
  };

  const startRecording = async () => {
    setValidationError('');
    setError('');
    clearRecordedClip();

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setValidationError(
        'Microphone recording is not supported in this browser. Switch to "Upload Audio File" instead.',
      );
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          channelCount: 1,
        },
      });
      mediaStreamRef.current = stream;
      recordedChunksRef.current = [];

      const preferredTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'];
      const supportedMime = preferredTypes.find((t) => MediaRecorder.isTypeSupported?.(t)) || '';
      const recorder = supportedMime ? new MediaRecorder(stream, { mimeType: supportedMime }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (evt) => {
        if (evt.data && evt.data.size > 0) {
          recordedChunksRef.current.push(evt.data);
        }
      };

      recorder.onstop = async () => {
        cleanupMediaTracks();
        setIsRecording(false);
        const elapsedOnStop = Number(((performance.now() - recordingStartMsRef.current) / 1000).toFixed(1));

        const rawBlob = new Blob(recordedChunksRef.current, {
          type: recorder.mimeType || 'audio/webm',
        });
        if (rawBlob.size <= 0 || elapsedOnStop < MIN_RECORDING_SECONDS) {
          setValidationError(
            `Recording was too short (${elapsedOnStop}s). Please read the prompt aloud for at least ${MIN_RECORDING_SECONDS} seconds (up to 12 seconds).`,
          );
          setElapsedSeconds(0);
          return;
        }

        setIsProcessingRecording(true);
        try {
          const { file, durationSeconds } = await convertBlobToCappedWavFile(
            rawBlob,
            MAX_RECORDING_SECONDS,
          );
          const finalDur = durationSeconds ?? Math.min(elapsedOnStop, MAX_RECORDING_SECONDS);
          if (finalDur < MIN_RECORDING_SECONDS) {
            setValidationError(
              `Recording duration (${finalDur}s) is too short. Please record at least ${MIN_RECORDING_SECONDS} seconds.`,
            );
            return;
          }
          const preview = URL.createObjectURL(file);
          setRecordedPreviewUrl(preview);
          setSelectedFile(file);
          setDetectedDuration(finalDur);
          setElapsedSeconds(finalDur);
        } catch (convErr) {
          setError(convErr?.message || 'Could not process recorded microphone audio.');
        } finally {
          setIsProcessingRecording(false);
        }
      };

      recordingStartMsRef.current = performance.now();
      setElapsedSeconds(0);
      setIsRecording(true);
      recorder.start(200);

      timerIntervalRef.current = setInterval(() => {
        const secs = Math.min(
          DISPLAY_MAX_SECONDS,
          (performance.now() - recordingStartMsRef.current) / 1000,
        );
        setElapsedSeconds(Number(secs.toFixed(1)));
      }, 50);

      autoStopTimeoutRef.current = setTimeout(() => {
        stopRecording();
      }, MAX_RECORDING_SECONDS * 1000);
    } catch (micErr) {
      cleanupMediaTracks();
      setIsRecording(false);
      setError(
        micErr?.name === 'NotAllowedError'
          ? 'Microphone access was denied. Allow microphone permission in your browser or upload an audio file instead.'
          : micErr?.message || 'Unable to access your microphone.',
      );
    }
  };

  const handleFileChange = (e) => {
    setValidationError('');
    clearRecordedClip();
    const file = e.target.files?.[0];
    if (!file) return;

    const lower = file.name.toLowerCase();
    const hasBlockedExt = BLOCKED_EXTENSIONS.some((ext) => lower.endsWith(ext));
    const lowerType = (file.type || '').toLowerCase();
    if (hasBlockedExt || lowerType.startsWith('text/') || lowerType.startsWith('image/')) {
      setValidationError(
        'Unsupported non-media file. Please upload an audio or video file (such as WAV, MP3, MP4, M4A, OGG, FLAC, or WebM).',
      );
      setSelectedFile(null);
      return;
    }

    if (file.size <= 0) {
      setValidationError('Selected media file is empty.');
      setSelectedFile(null);
      return;
    }

    if (file.size > MAX_MB * 1024 * 1024) {
      setValidationError(`Media file exceeds the ${MAX_MB} MB limit.`);
      setSelectedFile(null);
      return;
    }

    setSelectedFile(file);

    const objectUrl = URL.createObjectURL(file);
    const isVideoInput =
      lowerType.startsWith('video/') ||
      ['.mp4', '.mpeg', '.mpg', '.mov', '.mkv', '.avi', '.webm', '.3gp'].some((ext) =>
        lower.endsWith(ext),
      );
    const mediaEl = document.createElement(isVideoInput ? 'video' : 'audio');
    mediaEl.preload = 'metadata';
    mediaEl.src = objectUrl;
    mediaEl.addEventListener('loadedmetadata', () => {
      const dur = Number(mediaEl.duration.toFixed(1));
      setDetectedDuration(Number.isFinite(dur) ? dur : null);
      URL.revokeObjectURL(objectUrl);
    });
    mediaEl.addEventListener('error', () => {
      setDetectedDuration(null);
      URL.revokeObjectURL(objectUrl);
    });
  };

  const handleSaveAndContinue = async (e) => {
    e.preventDefault();
    setValidationError('');
    setError('');

    if (!consentConfirmed) {
      setValidationError(
        'You must confirm that the voice recording belongs to you or that you have explicit authorization.',
      );
      return;
    }

    if (!selectedFile) {
      if (project?.voice_reference) {
        if (referenceText.trim() !== (project.voice_reference.reference_text || '').trim()) {
          setUploading(true);
          try {
            const updatedProfile = await voiceService.updateVoiceReferenceText(
              projectId,
              referenceText.trim(),
            );
            setProject((prev) => ({
              ...prev,
              voice_reference: updatedProfile,
              has_voice_reference: true,
            }));
          } catch (err) {
            setError(err.message);
            setUploading(false);
            return;
          } finally {
            setUploading(false);
          }
        }
        navigate(`/projects/${projectId}/output-format`);
        return;
      }
      setValidationError('Please record your voice (up to 12 seconds) or select an audio file first.');
      return;
    }

    if (!referenceText.trim()) {
      setValidationError('Reference transcript matching the voice recording is required.');
      return;
    }

    if (detectedDuration !== null && detectedDuration < 1) {
      setValidationError('Recording must be at least 1 second long.');
      return;
    }
    if (detectedDuration !== null && detectedDuration >= 12.1) {
      setValidationError(
        `Recording (${detectedDuration}s) must be under 12 seconds for F5-TTS voice cloning. Please use the built-in 12-second recorder or trim the file.`,
      );
      return;
    }

    setUploading(true);
    setUploadProgress(0);
    try {
      const refRecord = await voiceService.uploadReference(
        projectId,
        {
          file: selectedFile,
          consentConfirmed,
          authorizationType,
          consentTextVersion: 'v1.0-2026-11',
          referenceText: referenceText.trim(),
        },
        (evt) => {
          if (evt.total) {
            setUploadProgress(Math.round((evt.loaded / evt.total) * 100));
          }
        },
      );
      if (playbackUrl) {
        URL.revokeObjectURL(playbackUrl);
        setPlaybackUrl('');
      }
      setProject((prev) => ({ ...prev, voice_reference: refRecord, has_voice_reference: true }));
      setReferenceText(refRecord.reference_text || referenceText.trim());
      clearRecordedClip();
      const refreshedProfiles = await voiceService.listProfiles().catch(() => []);
      if (Array.isArray(refreshedProfiles)) setExistingProfiles(refreshedProfiles);
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleSelectExistingProfile = async (profile) => {
    setValidationError('');
    setError('');
    setSelectingProfileId(profile.id);
    try {
      const refRecord = await voiceService.selectExistingReference(projectId, {
        voiceProfileId: profile.id,
        consentConfirmed: true,
      });
      if (playbackUrl) {
        URL.revokeObjectURL(playbackUrl);
        setPlaybackUrl('');
      }
      setProject((prev) => ({ ...prev, voice_reference: refRecord, has_voice_reference: true }));
      setConsentConfirmed(Boolean(refRecord.consent?.consent_confirmed ?? true));
      setAuthorizationType(refRecord.consent?.authorization_type || 'self_owned');
      setReferenceText(refRecord.reference_text || GUIDED_VOICE_PROMPTS[0].text);
      clearRecordedClip();
    } catch (err) {
      setError(err.message);
    } finally {
      setSelectingProfileId('');
    }
  };

  const handleLoadAudioPreview = async () => {
    if (!project?.voice_reference?.id) return;
    setLoadingAudio(true);
    setError('');
    try {
      if (playbackUrl) URL.revokeObjectURL(playbackUrl);
      const url = await voiceService.fetchAudioObjectUrl(project.voice_reference.id);
      setPlaybackUrl(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingAudio(false);
    }
  };

  const handleDeleteReference = async () => {
    setError('');
    setDeleting(true);
    try {
      await voiceService.deleteReference(projectId);
      if (playbackUrl) {
        URL.revokeObjectURL(playbackUrl);
        setPlaybackUrl('');
      }
      setProject((prev) => ({ ...prev, voice_reference: null, has_voice_reference: false }));
      clearRecordedClip();
    } catch (err) {
      setError(err.message);
    } finally {
      setDeleting(false);
    }
  };

  const remainingSeconds = Math.max(0, Number((DISPLAY_MAX_SECONDS - elapsedSeconds).toFixed(1)));
  const timerPercent = Math.min(100, Math.round((elapsedSeconds / DISPLAY_MAX_SECONDS) * 100));

  return (
    <AppShell
      title={project ? `${project.title} — Voice Reference` : 'Voice Reference Studio'}
      subtitle="Read the guided prompt aloud for up to 12 seconds — your recording & transcript are saved privately together"
    >
      <ProjectStepper projectId={projectId} currentStep="voice" project={project} />

      {loading ? (
        <LoadingState title="Loading voice reference studio..." />
      ) : (
        <div className="mx-auto max-w-3xl space-y-6">
          <VoiceNoticeBanner />
          <ErrorBanner message={error} onDismiss={() => setError('')} />

          <div className="app-card p-6 sm:p-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-[var(--text)]">
                  Record Authorized Voice Sample (Under 12 Seconds)
                </h2>
                <p className="mt-1 text-xs text-[var(--text-muted)]">
                  F5-TTS works best with a clear English voice clip under 12 seconds and its exact matching text.
                </p>
              </div>
              <div className="inline-flex rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-1 text-xs font-medium">
                <button
                  type="button"
                  onClick={() => {
                    setInputMode('record');
                    setValidationError('');
                  }}
                  className={`rounded-[6px] px-3 py-1.5 transition-colors duration-150 ${
                    inputMode === 'record'
                      ? 'bg-[var(--accent)] text-[var(--surface)]'
                      : 'text-[var(--text-muted)] hover:text-[var(--text)]'
                  }`}
                >
                  Mic Recorder (12s)
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (isRecording) stopRecording();
                    setInputMode('upload');
                    setValidationError('');
                  }}
                  className={`rounded-[6px] px-3 py-1.5 transition-colors duration-150 ${
                    inputMode === 'upload'
                      ? 'bg-[var(--accent)] text-[var(--surface)]'
                      : 'text-[var(--text-muted)] hover:text-[var(--text)]'
                  }`}
                >
                  Upload File
                </button>
              </div>
            </div>

            {project?.voice_reference && (
              <div className="app-card mt-5 space-y-3 border-l-4 border-l-[var(--success)] p-4">
                <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                  <div className="flex items-start gap-2.5">
                    <CheckCircle2 size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-[var(--success)]" />
                    <div className="text-sm">
                      <p className="font-semibold text-[var(--text)]">
                        Authorized Voice Profile Stored Privately
                      </p>
                      <p className="text-xs text-[var(--text-muted)]">
                        {project.voice_reference.duration_seconds}s • {project.voice_reference.mime_type} •{' '}
                        {(project.voice_reference.file_size_bytes / 1024).toFixed(0)} KB • Consent:{' '}
                        {project.voice_reference.consent?.authorization_type || 'confirmed'}
                      </p>
                      {project.voice_reference.reference_text && (
                        <p className="mt-1 text-xs italic text-[var(--text)]">
                          &ldquo;{project.voice_reference.reference_text}&rdquo;
                        </p>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={loadingAudio}
                      onClick={handleLoadAudioPreview}
                      className="btn-secondary px-3 py-1.5 text-xs"
                    >
                      {loadingAudio ? (
                        <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />
                      ) : (
                        <Play size={14} strokeWidth={1.75} />
                      )}
                      Listen
                    </button>
                    <button
                      type="button"
                      disabled={deleting}
                      onClick={handleDeleteReference}
                      className="btn-danger px-3 py-1.5 text-xs"
                    >
                      {deleting ? (
                        <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />
                      ) : (
                        <Trash2 size={14} strokeWidth={1.75} />
                      )}
                      Delete
                    </button>
                  </div>
                </div>

                {playbackUrl && <StudioAudioPlayer src={playbackUrl} label="Saved voice reference" autoPlay />}
              </div>
            )}

            <form onSubmit={handleSaveAndContinue} className="mt-6 space-y-5">
              {/* Guided Reading Prompt */}
              <div className="space-y-3 rounded-[var(--radius-card)] border border-[var(--border)] bg-[var(--bg)] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wide text-[var(--accent)]">
                    {inputMode === 'record' ? '1. Read This Script Aloud' : '1. Reference Transcript'}
                  </span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {GUIDED_VOICE_PROMPTS.map((prompt) => (
                      <button
                        key={prompt.id}
                        type="button"
                        disabled={isRecording}
                        onClick={() => handleSelectPrompt(prompt)}
                        className={`rounded-[var(--radius-control)] border px-2.5 py-1 text-xs font-medium transition-colors duration-150 ${
                          selectedPromptId === prompt.id && !editingPrompt
                            ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                            : 'border-[var(--border)] bg-[var(--surface)] text-[var(--text-muted)] hover:text-[var(--text)]'
                        }`}
                      >
                        {prompt.label}
                      </button>
                    ))}
                    <button
                      type="button"
                      disabled={isRecording}
                      onClick={() => setEditingPrompt((prev) => !prev)}
                      className="btn-secondary px-2.5 py-1 text-xs"
                    >
                      {editingPrompt ? 'Done Editing' : 'Edit Text'}
                    </button>
                  </div>
                </div>

                {editingPrompt || inputMode === 'upload' ? (
                  <textarea
                    id="voice-reference-transcript"
                    rows={3}
                    value={referenceText}
                    onChange={(e) => setReferenceText(e.target.value)}
                    placeholder="Type the exact transcript spoken in your voice recording..."
                    className="app-input px-3 py-2 text-sm leading-relaxed"
                  />
                ) : (
                  <p className="rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--surface)] p-4 text-base font-medium leading-relaxed text-[var(--text)]">
                    &ldquo;{referenceText}&rdquo;
                  </p>
                )}
                <p className="text-xs text-[var(--text-muted)]">
                  This text is automatically saved as your exact reference transcript alongside the recording.
                </p>
              </div>

              {/* Mode A: Built-in 12-Second Browser Microphone Recorder */}
              {inputMode === 'record' ? (
                <div className="space-y-4 rounded-[var(--radius-card)] border border-[var(--border)] bg-[var(--bg)] p-5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <span className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                        2. Record Voice (12 Seconds Max)
                      </span>
                      <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                        {isRecording
                          ? `Recording now — ${remainingSeconds.toFixed(1)}s remaining (auto-stops under 12s)`
                          : selectedFile
                            ? `Captured ${detectedDuration ?? elapsedSeconds}s WAV clip ready to save.`
                            : 'Click Start Recording and read the script above clearly.'}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 text-right tabular-nums">
                      {isRecording && <span className="h-2.5 w-2.5 rounded-full bg-[var(--error)]" />}
                      <span
                        className={`text-xl font-semibold ${
                          isRecording ? 'text-[var(--error)]' : 'text-[var(--text)]'
                        }`}
                      >
                        {elapsedSeconds.toFixed(1)}s
                      </span>
                      <span className="text-xs text-[var(--text-muted)]">/ {DISPLAY_MAX_SECONDS}.0s</span>
                    </div>
                  </div>

                  {/* Plain Timer Progress Bar */}
                  <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--border)]">
                    <div
                      className={`h-full transition-all duration-75 ${
                        isRecording ? 'bg-[var(--error)]' : 'bg-[var(--accent)]'
                      }`}
                      style={{ width: `${timerPercent}%` }}
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    {!isRecording ? (
                      <button
                        type="button"
                        disabled={isProcessingRecording || uploading}
                        onClick={startRecording}
                        className="btn-primary px-4 py-2 text-sm"
                      >
                        {isProcessingRecording ? (
                          <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
                        ) : (
                          <Mic size={16} strokeWidth={1.75} />
                        )}
                        {isProcessingRecording
                          ? 'Preparing WAV...'
                          : selectedFile
                            ? 'Re-record (12s Max)'
                            : 'Start Recording (12s Max)'}
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={stopRecording}
                        className="btn-danger px-4 py-2 text-sm"
                      >
                        <Square size={16} strokeWidth={1.75} />
                        Stop Recording
                      </button>
                    )}

                    {selectedFile && !isRecording && (
                      <button
                        type="button"
                        onClick={clearRecordedClip}
                        className="btn-secondary px-3.5 py-2 text-xs"
                      >
                        <RotateCcw size={14} strokeWidth={1.75} />
                        Clear Clip
                      </button>
                    )}
                  </div>

                  {recordedPreviewUrl && (
                    <div className="space-y-2 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--surface)] p-3.5">
                      <p className="text-xs font-semibold text-[var(--success)]">
                        Preview New Recording ({detectedDuration}s • WAV)
                      </p>
                      <StudioAudioPlayer src={recordedPreviewUrl} label="New recording" />
                    </div>
                  )}
                </div>
              ) : (
                /* Mode B: Optional File Upload (< 12s) */
                <label
                  htmlFor="voice-file-input"
                  className="flex cursor-pointer flex-col items-center justify-center rounded-[var(--radius-card)] border-2 border-dashed border-[var(--border)] bg-[var(--bg)] p-8 text-center transition-colors duration-150 hover:border-[var(--accent)]"
                >
                  <UploadCloud size={28} strokeWidth={1.75} className="text-[var(--accent)]" />
                  <p className="mt-3 text-sm font-semibold text-[var(--text)]">
                    {selectedFile ? selectedFile.name : 'Click to select a voice audio file (under 12 seconds)'}
                  </p>
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    {selectedFile
                      ? `${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB${
                          detectedDuration ? ` • ${detectedDuration}s detected` : ''
                        }`
                      : 'WAV, MP3, M4A, OGG, or WebM under 12s • Private server storage'}
                  </p>
                  <input
                    id="voice-file-input"
                    type="file"
                    accept="audio/*,video/*,.mp3,.mp4,.wav,.mpeg,.mpg,.m4a,.aac,.ogg,.oga,.opus,.flac,.wma,.webm,.mov,.mkv,.avi,.3gp"
                    onChange={handleFileChange}
                    className="sr-only"
                  />
                </label>
              )}

              {uploading && (
                <div className="space-y-1.5">
                  <div className="flex justify-between text-xs text-[var(--text-muted)]">
                    <span>Saving &amp; validating voice clip...</span>
                    <span>{uploadProgress}%</span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-[var(--border)]">
                    <div
                      className="h-full bg-[var(--accent)] transition-all"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                </div>
              )}

              <fieldset className="space-y-3 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-4">
                <legend className="px-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                  Speaker Authorization &amp; Consent
                </legend>

                <div className="grid gap-2.5 sm:grid-cols-2">
                  <label
                    className={`flex cursor-pointer items-center gap-2.5 rounded-[var(--radius-control)] border p-3 text-xs font-medium ${
                      authorizationType === 'self_owned'
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                        : 'border-[var(--border)] bg-[var(--surface)] text-[var(--text)]'
                    }`}
                  >
                    <input
                      type="radio"
                      name="authType"
                      value="self_owned"
                      checked={authorizationType === 'self_owned'}
                      onChange={() => setAuthorizationType('self_owned')}
                      className="app-checkbox"
                    />
                    <Mic size={16} strokeWidth={1.75} />
                    <span>This is my own voice</span>
                  </label>
                  <label
                    className={`flex cursor-pointer items-center gap-2.5 rounded-[var(--radius-control)] border p-3 text-xs font-medium ${
                      authorizationType === 'documented_authorization'
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                        : 'border-[var(--border)] bg-[var(--surface)] text-[var(--text)]'
                    }`}
                  >
                    <input
                      type="radio"
                      name="authType"
                      value="documented_authorization"
                      checked={authorizationType === 'documented_authorization'}
                      onChange={() => setAuthorizationType('documented_authorization')}
                      className="app-checkbox"
                    />
                    <FileAudio size={16} strokeWidth={1.75} />
                    <span>I hold explicit speaker authorization</span>
                  </label>
                </div>

                <label className="flex cursor-pointer items-start gap-2.5 pt-1 text-sm text-[var(--text)]">
                  <input
                    id="consent-checkbox"
                    type="checkbox"
                    checked={consentConfirmed}
                    onChange={(e) => setConsentConfirmed(e.target.checked)}
                    className="app-checkbox mt-1 h-4 w-4 rounded"
                  />
                  <span>
                    I confirm that this voice recording belongs to me or that I have explicit
                    authorization from the speaker to use it for voice-matched narration.
                  </span>
                </label>
              </fieldset>

              {(validationError || error) && (
                <p role="alert" className="text-xs text-[var(--error)]">
                  {validationError || error}
                </p>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-5">
                <button
                  type="submit"
                  disabled={uploading || isRecording || isProcessingRecording}
                  className="btn-primary px-5 py-2.5 text-sm"
                >
                  {uploading && <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />}
                  <span>{selectedFile ? 'Save Voice Sample & Transcript' : 'Continue with Current Voice'}</span>
                  <ArrowRight size={16} strokeWidth={1.75} />
                </button>

                {project?.voice_reference && (
                  <button
                    type="button"
                    onClick={() => navigate(`/projects/${projectId}/output-format`)}
                    className="text-sm font-medium text-[var(--accent)] hover:underline"
                  >
                    Next: Output Format →
                  </button>
                )}
              </div>
            </form>

            {existingProfiles.filter((p) => p.id !== project?.voice_reference?.id).length > 0 && (
              <div className="mt-6 border-t border-[var(--border)] pt-5">
                <h3 className="text-sm font-semibold text-[var(--text)]">
                  Or Select an Existing Authorized Voice Reference
                </h3>
                <p className="mt-1 text-xs text-[var(--text-muted)]">
                  Reuse one of your previously recorded private voice profiles along with its transcript.
                </p>
                <div className="mt-3 space-y-2">
                  {existingProfiles
                    .filter((p) => p.id !== project?.voice_reference?.id)
                    .map((profile) => (
                      <div
                        key={profile.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-3"
                      >
                        <div className="min-w-0 flex-1 text-xs">
                          <p className="font-semibold text-[var(--text)]">
                            {profile.project_title || 'Voice Reference'} ({profile.duration_seconds}s •{' '}
                            {profile.mime_type})
                          </p>
                          <p className="truncate text-[var(--text-muted)]">
                            {profile.reference_text
                              ? `Transcript: "${profile.reference_text}"`
                              : 'No transcript saved yet'}
                          </p>
                        </div>
                        <button
                          type="button"
                          disabled={Boolean(selectingProfileId)}
                          onClick={() => handleSelectExistingProfile(profile)}
                          className="btn-secondary px-3 py-1.5 text-xs"
                        >
                          {selectingProfileId === profile.id && (
                            <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />
                          )}
                          Use This Voice
                        </button>
                      </div>
                    ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
