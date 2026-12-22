import { Download, Film, Loader2, RefreshCw, ShieldAlert, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { ProjectStepper } from '../../components/ProjectStepper';
import { ErrorBanner, LoadingState } from '../../components/States';
import { StatusBadge } from '../../components/StatusBadge';
import { contentService, jobsService, projectsService } from '../../services';

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) return '—';
  const total = Math.max(0, Math.round(Number(seconds)));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return mins > 0 ? `${mins}m ${secs}s` : `${secs}s`;
}

export function ResultDownloadPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [draft, setDraft] = useState(null);
  const [downloads, setDownloads] = useState(null);
  const [videoObjectUrl, setVideoObjectUrl] = useState('');
  const [loadingVideo, setLoadingVideo] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const videoUrlRef = useRef('');

  useEffect(() => {
    videoUrlRef.current = videoObjectUrl;
  }, [videoObjectUrl]);

  useEffect(() => {
    return () => {
      if (videoUrlRef.current) URL.revokeObjectURL(videoUrlRef.current);
    };
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      projectsService.get(projectId),
      contentService.getDraft(projectId).catch(() => null),
      jobsService.getDownloadLinks(projectId).catch(() => null),
    ])
      .then(async ([proj, d, dl]) => {
        if (!active) return;
        setProject(proj);
        setDraft(d);
        setDownloads(dl);
        if (dl?.primary_asset?.id) {
          setLoadingVideo(true);
          try {
            const url = await jobsService.fetchRenderedFileObjectUrl(projectId, dl.primary_asset.id);
            if (!active) {
              URL.revokeObjectURL(url);
              return;
            }
            setVideoObjectUrl(url);
          } catch (err) {
            if (active) setError(err.message);
          } finally {
            if (active) setLoadingVideo(false);
          }
        }
      })
      .catch((err) => active && setError(err.message))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [projectId]);

  const handleDownloadVideo = async () => {
    if (!downloads?.primary_asset?.id) return;
    setError('');
    setDownloading(true);
    try {
      await jobsService.downloadRenderedFile(
        projectId,
        downloads.primary_asset.id,
        downloads.primary_asset.filename || 'presentation.mp4',
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setDownloading(false);
    }
  };

  const handleDeleteProject = async () => {
    try {
      await projectsService.remove(projectId);
      navigate('/dashboard');
    } catch (err) {
      setError(err.message);
    }
  };

  const slides = draft?.content_json?.slides || [];
  const primaryAsset = downloads?.primary_asset || null;

  return (
    <AppShell
      title={project ? `${project.title} — Narrated Video` : 'Final Video & Download'}
      subtitle="Play or download your 720p narrated MP4 video with synchronized F5-TTS voice output"
    >
      <ProjectStepper projectId={projectId} currentStep="result" project={project} />

      {loading ? (
        <LoadingState title="Loading narrated video deliverable..." />
      ) : error && !project ? (
        <ErrorBanner message={error} />
      ) : (
        <div className="space-y-6">
          <ErrorBanner message={error} onDismiss={() => setError('')} />

          {/* Deliverable Header */}
          <div className="app-card p-6">
            <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--radius-control)] bg-[var(--accent)] text-[var(--surface)]">
                  <Film size={20} strokeWidth={1.75} />
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-lg font-semibold text-[var(--text)]">{project.title}</h2>
                    <StatusBadge status={project.status} />
                  </div>
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    {primaryAsset
                      ? `720p MP4 Video • ${formatDuration(primaryAsset.duration_seconds)} • ${primaryAsset.size_label} • Synchronized F5-TTS voice narration`
                      : 'Video has not been rendered yet.'}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                <Link to={`/projects/${projectId}/progress`} className="btn-secondary px-3.5 py-2 text-xs">
                  <RefreshCw size={14} strokeWidth={1.75} />
                  {primaryAsset ? 'Re-render Video' : 'Render Video'}
                </Link>
                {primaryAsset && (
                  <button
                    type="button"
                    disabled={downloading}
                    onClick={handleDownloadVideo}
                    className="btn-primary px-4 py-2 text-sm"
                  >
                    {downloading ? (
                      <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
                    ) : (
                      <Download size={16} strokeWidth={1.75} />
                    )}
                    Download Video (.mp4)
                  </button>
                )}
              </div>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            {/* Video Player */}
            <div className="app-card p-6 lg:col-span-2">
              <h3 className="text-sm font-semibold text-[var(--text)]">Narrated Presentation Video Player</h3>

              <div className="mt-4 overflow-hidden rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--surface-muted)]">
                {loadingVideo ? (
                  <div className="flex aspect-video items-center justify-center text-xs text-[var(--text-muted)]">
                    <Loader2 size={18} strokeWidth={1.75} className="mr-2 animate-spin text-[var(--accent)]" />
                    Loading private MP4 stream...
                  </div>
                ) : videoObjectUrl ? (
                  <video controls src={videoObjectUrl} className="aspect-video w-full" />
                ) : (
                  <div className="flex aspect-video flex-col items-center justify-center gap-3 p-6 text-center text-sm text-[var(--text-muted)]">
                    <Film size={28} strokeWidth={1.75} className="text-[var(--accent)]" />
                    <p>No rendered MP4 video is available yet.</p>
                    <Link to={`/projects/${projectId}/progress`} className="btn-primary px-4 py-2 text-xs">
                      Generate Narrated Video (.mp4)
                    </Link>
                  </div>
                )}
              </div>

              {slides.length > 0 && (
                <div className="mt-5 grid gap-3 sm:grid-cols-3">
                  {slides.map((s, i) => (
                    <div
                      key={s.slide_id}
                      className="rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-3 text-xs"
                    >
                      <p className="font-semibold text-[var(--accent)]">Slide {i + 1}</p>
                      <p className="mt-1 line-clamp-1 font-medium text-[var(--text)]">{s.title}</p>
                      <p className="mt-1 tabular-nums text-[var(--text-muted)]">
                        {s.estimated_duration_seconds}s est.
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Deliverable & Privacy Purge */}
            <aside className="space-y-5">
              <div className="app-card p-5">
                <h3 className="text-sm font-semibold text-[var(--text)]">Final Video File</h3>
                {primaryAsset ? (
                  <div className="mt-3 flex items-center justify-between rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-3 text-xs">
                    <div className="min-w-0 pr-2">
                      <p className="truncate font-semibold text-[var(--text)]">{primaryAsset.filename}</p>
                      <p className="text-[var(--text-muted)]">
                        {primaryAsset.size_label} • {formatDuration(primaryAsset.duration_seconds)}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={downloading}
                      onClick={handleDownloadVideo}
                      className="btn-secondary p-2 text-[var(--accent)]"
                      aria-label={`Download ${primaryAsset.filename}`}
                    >
                      <Download size={16} strokeWidth={1.75} />
                    </button>
                  </div>
                ) : (
                  <p className="mt-2 text-xs text-[var(--text-muted)]">
                    Render the video to enable playback and MP4 download.
                  </p>
                )}
              </div>

              <div className="app-card border-l-4 border-l-[var(--error)] p-5">
                <div className="flex items-center gap-2 text-sm font-semibold text-[var(--error)]">
                  <ShieldAlert size={16} strokeWidth={1.75} />
                  Privacy &amp; Deletion Control
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--text-muted)]">
                  Permanently remove this project, its voice reference recording, generated audio, and rendered video.
                </p>
                <button type="button" onClick={handleDeleteProject} className="btn-danger mt-4 w-full px-4 py-2 text-xs">
                  <Trash2 size={14} strokeWidth={1.75} />
                  Delete Project &amp; Voice Data
                </button>
              </div>
            </aside>
          </div>
        </div>
      )}
    </AppShell>
  );
}
