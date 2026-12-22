import { ArrowRight, Loader2, UserPlus } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { PublicNavbar } from '../../components/PublicNavbar';
import { ErrorBanner } from '../../components/States';
import { useAuth } from '../../context/useAuth';

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    confirm_password: '',
    accept_policy: false,
  });
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const validate = () => {
    const errors = {};
    if (!form.full_name.trim()) errors.full_name = 'Full name is required.';
    if (!form.email.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) {
      errors.email = 'Enter a valid email address.';
    }
    if (form.password.length < 8) {
      errors.password = 'Password must be at least 8 characters.';
    }
    if (form.password !== form.confirm_password) {
      errors.confirm_password = 'Passwords do not match.';
    }
    if (!form.accept_policy) {
      errors.accept_policy = 'You must agree to the authorized-voice and privacy terms.';
    }
    return errors;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitError('');
    const errors = validate();
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setSubmitting(true);
    try {
      await register({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
      });
      navigate('/dashboard');
    } catch (err) {
      setSubmitError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <PublicNavbar />
      <main className="mx-auto flex max-w-md flex-col justify-center px-4 py-12 sm:py-16">
        <div className="app-card p-6 sm:p-8">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-[var(--radius-control)] bg-[var(--accent-soft)] text-[var(--accent)]">
              <UserPlus size={18} strokeWidth={1.75} />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-[var(--text)]">Create your account</h1>
              <p className="text-xs text-[var(--text-muted)]">
                Start building topic-researched narrated presentation videos
              </p>
            </div>
          </div>

          <div className="mt-5">
            <ErrorBanner message={submitError} onDismiss={() => setSubmitError('')} />
          </div>

          <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
            <div>
              <label htmlFor="reg-name" className="block text-sm font-medium text-[var(--text)]">
                Full name
              </label>
              <input
                id="reg-name"
                type="text"
                autoComplete="name"
                value={form.full_name}
                onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
                aria-invalid={Boolean(fieldErrors.full_name)}
                className="app-input mt-1.5 px-3 py-2 text-sm"
                placeholder="Alex Rivera"
              />
              {fieldErrors.full_name && (
                <p className="mt-1 text-xs text-[var(--error)]">{fieldErrors.full_name}</p>
              )}
            </div>

            <div>
              <label htmlFor="reg-email" className="block text-sm font-medium text-[var(--text)]">
                Email address
              </label>
              <input
                id="reg-email"
                type="email"
                autoComplete="email"
                value={form.email}
                onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
                aria-invalid={Boolean(fieldErrors.email)}
                className="app-input mt-1.5 px-3 py-2 text-sm"
                placeholder="alex@example.com"
              />
              {fieldErrors.email && (
                <p className="mt-1 text-xs text-[var(--error)]">{fieldErrors.email}</p>
              )}
            </div>

            <div>
              <label htmlFor="reg-password" className="block text-sm font-medium text-[var(--text)]">
                Password
              </label>
              <input
                id="reg-password"
                type="password"
                autoComplete="new-password"
                value={form.password}
                onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
                aria-invalid={Boolean(fieldErrors.password)}
                className="app-input mt-1.5 px-3 py-2 text-sm"
                placeholder="Minimum 8 characters"
              />
              {fieldErrors.password && (
                <p className="mt-1 text-xs text-[var(--error)]">{fieldErrors.password}</p>
              )}
            </div>

            <div>
              <label
                htmlFor="reg-confirm-password"
                className="block text-sm font-medium text-[var(--text)]"
              >
                Confirm password
              </label>
              <input
                id="reg-confirm-password"
                type="password"
                autoComplete="new-password"
                value={form.confirm_password}
                onChange={(e) => setForm((f) => ({ ...f, confirm_password: e.target.value }))}
                aria-invalid={Boolean(fieldErrors.confirm_password)}
                className="app-input mt-1.5 px-3 py-2 text-sm"
                placeholder="Re-enter password"
              />
              {fieldErrors.confirm_password && (
                <p className="mt-1 text-xs text-[var(--error)]">{fieldErrors.confirm_password}</p>
              )}
            </div>

            <div className="rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-3">
              <label className="flex cursor-pointer items-start gap-2.5 text-xs text-[var(--text-muted)]">
                <input
                  type="checkbox"
                  checked={form.accept_policy}
                  onChange={(e) => setForm((f) => ({ ...f, accept_policy: e.target.checked }))}
                  className="app-checkbox mt-0.5 h-4 w-4 rounded"
                />
                <span>
                  I understand VoicePresenter AI permits voice cloning only for my own voice or speakers with
                  documented authorization.
                </span>
              </label>
              {fieldErrors.accept_policy && (
                <p className="mt-1.5 text-xs text-[var(--error)]">{fieldErrors.accept_policy}</p>
              )}
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="btn-primary w-full px-4 py-2.5 text-sm"
            >
              {submitting ? (
                <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
              ) : (
                <ArrowRight size={16} strokeWidth={1.75} />
              )}
              <span>Create Account</span>
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-[var(--text-muted)]">
            Already have an account?{' '}
            <Link to="/login" className="font-medium text-[var(--accent)] hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
