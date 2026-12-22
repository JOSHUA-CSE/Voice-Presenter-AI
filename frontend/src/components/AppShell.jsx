import { FolderKanban, LogOut, Menu, PlusCircle, Settings, X } from 'lucide-react';
import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/useAuth';
import { IS_MOCK_MODE } from '../services';
import { BrandLogo } from './StudioPrimitives';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: FolderKanban },
  { to: '/projects/new', label: 'New Project', icon: PlusCircle },
  { to: '/settings', label: 'Settings & Privacy', icon: Settings },
];

function SidebarContent({ user, onNavigate, onLogout }) {
  return (
    <div className="flex h-full flex-col justify-between p-4">
      <div>
        <Link to="/" onClick={onNavigate} className="block px-1 py-1.5">
          <BrandLogo />
        </Link>

        <nav aria-label="Primary sidebar navigation" className="mt-6 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={onNavigate}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-[var(--radius-control)] px-3 py-2 text-sm font-medium transition-colors duration-150 ${
                    isActive
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                      : 'text-[var(--text-muted)] hover:bg-[var(--bg)] hover:text-[var(--text)]'
                  }`
                }
              >
                <Icon size={18} strokeWidth={1.75} />
                {item.label}
              </NavLink>
            );
          })}
        </nav>

        <div className="mt-6 rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg)] p-3 text-xs text-[var(--text-muted)]">
          <p className="font-semibold text-[var(--text)]">Voice privacy</p>
          <p className="mt-1">
            Uploaded voice audio is used only for speaker cloning and is never transcribed into slides.
          </p>
        </div>
      </div>

      <div className="space-y-3 border-t border-[var(--border)] pt-4">
        {user && (
          <div className="px-1">
            <p className="truncate text-sm font-medium text-[var(--text)]">{user.full_name}</p>
            <p className="truncate text-xs text-[var(--text-muted)]">{user.email}</p>
          </div>
        )}
        <button
          type="button"
          onClick={onLogout}
          className="flex w-full items-center gap-2 rounded-[var(--radius-control)] px-3 py-2 text-sm font-medium text-[var(--text-muted)] transition-colors duration-150 hover:bg-[var(--error-soft)] hover:text-[var(--error)]"
        >
          <LogOut size={18} strokeWidth={1.75} />
          Sign out
        </button>
      </div>
    </div>
  );
}

export function AppShell({ title, subtitle, children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      {sidebarOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[var(--text)]/25"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="relative z-10 w-64 border-r border-[var(--border)] bg-[var(--surface)]">
            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close navigation menu"
              className="btn-secondary absolute top-3.5 right-3.5 p-1.5"
            >
              <X size={18} strokeWidth={1.75} />
            </button>
            <SidebarContent
              user={user}
              onNavigate={() => setSidebarOpen(false)}
              onLogout={handleLogout}
            />
          </aside>
        </div>
      )}

      <div className="flex min-h-screen">
        <aside className="hidden w-60 shrink-0 border-r border-[var(--border)] bg-[var(--surface)] lg:block">
          <div className="sticky top-0 h-screen">
            <SidebarContent
              user={user}
              onNavigate={() => setSidebarOpen(false)}
              onLogout={handleLogout}
            />
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex items-center justify-between gap-4 border-b border-[var(--border)] bg-[var(--surface)] px-4 py-3.5 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                aria-label="Open navigation menu"
                className="btn-secondary p-2 lg:hidden"
              >
                <Menu size={18} strokeWidth={1.75} />
              </button>
              <div className="min-w-0">
                {title && (
                  <h1 className="truncate text-lg font-semibold text-[var(--text)] sm:text-xl">
                    {title}
                  </h1>
                )}
                {subtitle && (
                  <p className="truncate text-xs text-[var(--text-muted)] sm:text-sm">
                    {subtitle}
                  </p>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              {IS_MOCK_MODE && (
                <span className="hidden rounded-full bg-[var(--warning-soft)] px-2.5 py-1 text-xs font-medium text-[var(--warning)] sm:inline-flex">
                  Preview Mode
                </span>
              )}
              <Link to="/projects/new" className="btn-primary hidden px-3.5 py-2 text-xs sm:inline-flex">
                New Project
              </Link>
            </div>
          </header>

          <main className="mx-auto w-full max-w-[1100px] flex-1 px-4 py-6 sm:px-6 sm:py-8">
            {children}
          </main>
        </div>
      </div>
    </div>
  );
}
