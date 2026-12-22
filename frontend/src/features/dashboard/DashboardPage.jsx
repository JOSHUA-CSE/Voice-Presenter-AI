import { Clock, ExternalLink, Film, FolderPlus, Mic, Plus, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AppShell } from '../../components/AppShell';
import { EmptyState, ErrorBanner, LoadingState } from '../../components/States';
import { StatusBadge } from '../../components/StatusBadge';
import { projectsService } from '../../services';

function getNextRouteForProject(project) {
  if (!project.topic || project.topic.trim().length < 5) return `/projects/${project.id}/topic`;
  if (!project.has_voice_reference || !project.voice_reference?.reference_text?.trim()) {
    return `/projects/${project.id}/voice-upload`;
  }
  if (!project.has_generated_draft) return `/projects/${project.id}/output-format`;
  if (project.approval_status !== 'APPROVED') return `/projects/${project.id}/content-review`;
  if (!project.has_ready_narration && !project.has_rendered_video && project.status !== 'COMPLETED') {
    return `/projects/${project.id}/voice-preview`;
  }
  if (!project.has_rendered_video && project.status !== 'COMPLETED') {
    return `/projects/${project.id}/progress`;
  }
  return `/projects/${project.id}/result`;
}

export function DashboardPage() {
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const fetchProjects = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const list = await projectsService.list();
      setProjects(list);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    projectsService
      .list()
      .then((list) => {
        if (active) setProjects(list);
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
  }, []);

  const handleDelete = async (projectId) => {
    try {
      await projectsService.remove(projectId);
      setProjects((prev) => prev.filter((p) => p.id !== projectId));
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <AppShell
      title="Projects Dashboard"
      subtitle="Create, review, and download your narrated MP4 presentations"
    >
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm font-medium text-[var(--text-muted)]">
          All Projects ({projects.length})
        </p>

        <Link to="/projects/new" className="btn-primary px-4 py-2 text-sm">
          <Plus size={16} strokeWidth={1.75} />
          New Project
        </Link>
      </div>

      <div className="mb-6">
        <ErrorBanner message={error} onRetry={fetchProjects} onDismiss={() => setError('')} />
      </div>

      {loading ? (
        <LoadingState title="Loading your projects..." subtitle="Fetching saved drafts and job statuses." />
      ) : projects.length === 0 ? (
        <EmptyState
          icon={FolderPlus}
          title="No presentation projects yet"
          description="Start by entering a presentation topic and recording a short 12-second voice sample."
          action={
            <Link to="/projects/new" className="btn-primary px-4 py-2 text-sm">
              <Plus size={16} strokeWidth={1.75} />
              Create First Project
            </Link>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {projects.map((project) => {
            const nextRoute = getNextRouteForProject(project);
            return (
              <article key={project.id} className="app-card flex flex-col justify-between p-5">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-soft)] px-2.5 py-0.5 text-xs font-medium text-[var(--accent)]">
                      <Film size={12} strokeWidth={1.75} />
                      MP4 Video
                    </span>
                    <StatusBadge status={project.status} />
                  </div>

                  <h2 className="mt-3 line-clamp-2 text-base font-semibold text-[var(--text)]">
                    {project.title}
                  </h2>
                  <p className="mt-1 line-clamp-2 text-xs text-[var(--text-muted)]">{project.topic}</p>

                  <div className="mt-4 flex flex-wrap items-center gap-3 text-xs text-[var(--text-muted)]">
                    <span className="inline-flex items-center gap-1">
                      <Clock size={14} strokeWidth={1.75} />
                      {Math.round(project.target_duration_seconds / 60)} min
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Mic size={14} strokeWidth={1.75} />
                      {project.voice_reference ? 'Voice linked' : 'No voice yet'}
                    </span>
                    <span className="capitalize">{project.audience}</span>
                  </div>
                </div>

                <div className="mt-5 flex items-center justify-between gap-2 border-t border-[var(--border)] pt-4">
                  <Link
                    to={nextRoute}
                    className="inline-flex items-center gap-1.5 rounded-[var(--radius-control)] bg-[var(--accent-soft)] px-3 py-1.5 text-xs font-medium text-[var(--accent)] transition-colors duration-150 hover:bg-[var(--accent)] hover:text-[var(--surface)]"
                  >
                    Open Workflow
                    <ExternalLink size={14} strokeWidth={1.75} />
                  </Link>

                  <button
                    type="button"
                    onClick={() => handleDelete(project.id)}
                    aria-label={`Delete project ${project.title}`}
                    className="rounded-[var(--radius-control)] p-1.5 text-[var(--text-muted)] transition-colors duration-150 hover:bg-[var(--error-soft)] hover:text-[var(--error)]"
                  >
                    <Trash2 size={16} strokeWidth={1.75} />
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
