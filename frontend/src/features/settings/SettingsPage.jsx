import { FileAudio, Loader2, Save, ShieldCheck, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { AppShell } from '../../components/AppShell';
import { ErrorBanner } from '../../components/States';
import { StudioToast } from '../../components/StudioPrimitives';
import { useAuth } from '../../context/useAuth';
import { voiceService } from '../../services';

export function SettingsPage() {
  const { user, updateUserSettings } = useAuth();

  const [fullName, setFullName] = useState(user?.full_name || '');
  const [retentionHours, setRetentionHours] = useState(user?.retention_hours || 24);
  const [disclosure, setDisclosure] = useState(user?.synthetic_disclosure_enabled ?? true);
  const [profiles, setProfiles] = useState([]);
  const [loadingProfiles, setLoadingProfiles] = useState(true);
  const [deletingProfileId, setDeletingProfileId] = useState('');
  const [savedNotice, setSavedNotice] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    voiceService
      .listProfiles()
      .then((data) => {
        if (active) setProfiles(data);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoadingProfiles(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    setError('');
    setSavedNotice('');
    try {
      await updateUserSettings({
        full_name: fullName.trim() || user?.full_name,
        retention_hours: Number(retentionHours),
        synthetic_disclosure_enabled: disclosure,
      });
      setSavedNotice('Settings saved.');
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDeleteProfile = async (profileId) => {
    setError('');
    setSavedNotice('');
    setDeletingProfileId(profileId);
    try {
      await voiceService.deleteProfile(profileId);
      setProfiles((prev) => prev.filter((p) => p.id !== profileId));
      setSavedNotice('Voice recording and database record deleted.');
    } catch (err) {
      setError(err.message);
    } finally {
      setDeletingProfileId('');
    }
  };

  return (
    <AppShell
      title="Account & Privacy Settings"
      subtitle="Manage profile preferences, retention policy, and stored voice recordings"
    >
      <div className="mx-auto max-w-3xl space-y-6">
        <ErrorBanner message={error} onDismiss={() => setError('')} />
        <StudioToast tone="success" message={savedNotice} onDismiss={() => setSavedNotice('')} />

        <form onSubmit={handleSave} className="app-card space-y-6 p-6">
          <h2 className="text-base font-semibold text-[var(--text)]">Profile Details</h2>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="set-name" className="block text-sm font-medium text-[var(--text)]">
                Full Name
              </label>
              <input
                id="set-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="app-input mt-1.5 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="set-email" className="block text-sm font-medium text-[var(--text)]">
                Email Address
              </label>
              <input
                id="set-email"
                type="email"
                disabled
                value={user?.email || ''}
                className="app-input mt-1.5 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="border-t border-[var(--border)] pt-5">
            <div className="flex items-center gap-2 text-base font-semibold text-[var(--text)]">
              <ShieldCheck size={18} strokeWidth={1.75} className="text-[var(--accent)]" />
              Voice Privacy &amp; Retention Policy
            </div>

            <div className="mt-4 space-y-4">
              <div>
                <label htmlFor="set-retention" className="block text-sm font-medium text-[var(--text)]">
                  Auto-delete raw voice references after
                </label>
                <select
                  id="set-retention"
                  value={retentionHours}
                  onChange={(e) => setRetentionHours(Number(e.target.value))}
                  className="app-input mt-1.5 max-w-xs px-3 py-2 text-sm"
                >
                  <option value={1}>1 hour after upload</option>
                  <option value={24}>24 hours (Recommended default)</option>
                  <option value={72}>72 hours</option>
                </select>
              </div>

              <label className="flex cursor-pointer items-start gap-2.5 text-sm text-[var(--text)]">
                <input
                  type="checkbox"
                  checked={disclosure}
                  onChange={(e) => setDisclosure(e.target.checked)}
                  className="app-checkbox mt-1 h-4 w-4 rounded"
                />
                <span>
                  Include AI voice-matched narration disclosure badge in exported metadata.
                </span>
              </label>
            </div>
          </div>

          <div className="flex justify-end border-t border-[var(--border)] pt-5">
            <button type="submit" className="btn-primary px-5 py-2 text-sm">
              <Save size={16} strokeWidth={1.75} />
              Save Settings
            </button>
          </div>
        </form>

        {/* Uploaded Voice Profiles Management */}
        <section className="app-card p-6">
          <div className="flex items-center gap-2">
            <FileAudio size={18} strokeWidth={1.75} className="text-[var(--accent)]" />
            <h2 className="text-base font-semibold text-[var(--text)]">Your Stored Voice Profiles</h2>
          </div>
          <p className="mt-1 text-xs text-[var(--text-muted)]">
            Voice profiles are stored privately and never transcribed or shared with content-generation models.
          </p>

          {loadingProfiles ? (
            <div className="mt-4 flex items-center gap-2 text-xs text-[var(--text-muted)]">
              <Loader2 size={16} strokeWidth={1.75} className="animate-spin text-[var(--accent)]" />
              Loading voice profiles...
            </div>
          ) : profiles.length === 0 ? (
            <p className="mt-4 rounded-[var(--radius-control)] border border-dashed border-[var(--border)] bg-[var(--bg)] p-4 text-xs text-[var(--text-muted)]">
              You have no active voice reference recordings stored.
            </p>
          ) : (
            <ul className="mt-4 space-y-3">
              {profiles.map((p) => (
                <li
                  key={p.id}
                  className="flex flex-col justify-between gap-3 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-4 text-xs sm:flex-row sm:items-center"
                >
                  <div>
                    <p className="font-semibold text-[var(--text)]">Project: {p.project_title}</p>
                    <p className="mt-0.5 text-[var(--text-muted)]">
                      {p.duration_seconds}s • {p.mime_type} • {(p.file_size_bytes / 1024).toFixed(0)} KB • Consent:{' '}
                      {p.consent?.authorization_type}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={deletingProfileId === p.id}
                    onClick={() => handleDeleteProfile(p.id)}
                    className="btn-danger px-3 py-1.5 text-xs"
                  >
                    {deletingProfileId === p.id ? (
                      <Loader2 size={14} strokeWidth={1.75} className="animate-spin" />
                    ) : (
                      <Trash2 size={14} strokeWidth={1.75} />
                    )}
                    Delete Recording
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </AppShell>
  );
}
