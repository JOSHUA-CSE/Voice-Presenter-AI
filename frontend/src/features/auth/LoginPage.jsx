import { ArrowRight, Loader2, LogIn } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { PublicNavbar } from '../../components/PublicNavbar';
import { ErrorBanner } from '../../components/States';
import { useAuth } from '../../context/useAuth';

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitError('');
    const errors = {};
    if (!email.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      errors.email = 'Enter a valid email address.';
    }
    if (!password) {
      errors.password = 'Password is required.';
    }
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setSubmitting(true);
    try {
      await login({ email: email.trim(), password });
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
      <main className="mx-auto flex max-w-md flex-col justify-center px-4 py-14 sm:py-20">
        <div className="app-card p-6 sm:p-8">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-[var(--radius-control)] bg-[var(--accent-soft)] text-[var(--accent)]">
              <LogIn size={18} strokeWidth={1.75} />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-[var(--text)]">Log in</h1>
              <p className="text-xs text-[var(--text-muted)]">
                Sign in to manage your VoicePresenter AI projects
              </p>
            </div>
          </div>

          <div className="mt-5">
            <ErrorBanner message={submitError} onDismiss={() => setSubmitError('')} />
          </div>

          <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
            <div>
              <label htmlFor="login-email" className="block text-sm font-medium text-[var(--text)]">
                Email address
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-invalid={Boolean(fieldErrors.email)}
                className="app-input mt-1.5 px-3 py-2 text-sm"
                placeholder="you@example.com"
              />
              {fieldErrors.email && (
                <p className="mt-1 text-xs text-[var(--error)]">{fieldErrors.email}</p>
              )}
            </div>

            <div>
              <label htmlFor="login-password" className="block text-sm font-medium text-[var(--text)]">
                Password
              </label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-invalid={Boolean(fieldErrors.password)}
                className="app-input mt-1.5 px-3 py-2 text-sm"
              />
              {fieldErrors.password && (
                <p className="mt-1 text-xs text-[var(--error)]">{fieldErrors.password}</p>
              )}
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="btn-primary mt-2 w-full px-4 py-2.5 text-sm"
            >
              {submitting ? (
                <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
              ) : (
                <ArrowRight size={16} strokeWidth={1.75} />
              )}
              <span>Sign In</span>
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-[var(--text-muted)]">
            New to VoicePresenter AI?{' '}
            <Link to="/register" className="font-medium text-[var(--accent)] hover:underline">
              Create an account
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
