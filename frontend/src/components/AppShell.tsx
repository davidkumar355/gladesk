import type { ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import type { User } from '../types';

interface AppShellProps {
  user: User;
  pendingReminders?: number;
  onLogout: () => void;
  showFab?: boolean;
  hideChrome?: boolean;
  children: ReactNode;
}

export function AppShell({
  user,
  pendingReminders = 0,
  onLogout,
  showFab = false,
  hideChrome = false,
  children,
}: AppShellProps) {
  const location = useLocation();
  const navigate = useNavigate();

  if (hideChrome) {
    return (
      <div className="min-h-screen w-full max-w-[440px] md:max-w-2xl mx-auto bg-surface flex flex-col">
        {children}
      </div>
    );
  }

  const isOwner = user.role === 'OWNER';
  const navItems = [
    { to: '/', label: 'Home', icon: 'home', match: (p: string) => p === '/' },
    { to: '/members', label: 'Members', icon: 'group', match: (p: string) => p.startsWith('/members') },
    { to: '/history', label: 'History', icon: 'history', match: (p: string) => p.startsWith('/history') },
    {
      to: '/reminders',
      label: 'Reminders',
      icon: 'notifications',
      badge: pendingReminders,
      match: (p: string) => p.startsWith('/reminders'),
    },
    isOwner
      ? { to: '/reports', label: 'Reports', icon: 'bar_chart', match: (p: string) => p.startsWith('/reports') }
      : { to: '/import', label: 'Import', icon: 'upload_file', match: (p: string) => p.startsWith('/import') },
  ];

  return (
    <div className="min-h-screen w-full max-w-[440px] md:max-w-5xl mx-auto bg-surface flex flex-col relative pb-24 md:pb-10">
      {/* Top Header */}
      <header className="px-4 pt-3 pb-2.5 flex items-center justify-between gap-2 border-b border-border/60">
        <div className="flex items-center gap-5">
          <Link to="/" className="inline-flex items-baseline" aria-label="GlaDesk Home">
            <span className="font-headline text-[24px] font-bold text-on-surface tracking-tight">Glad</span>
            <span className="font-headline text-[24px] font-bold text-primary tracking-tight">esk</span>
          </Link>

          {/* Desktop Navigation */}
          <nav className="hidden md:flex items-center gap-1" aria-label="Desktop navigation">
            {navItems.map((item) => {
              const active = item.match(location.pathname);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`inline-flex items-center gap-1.5 min-h-[44px] px-3 rounded font-label text-[13px] font-semibold transition-colors ${
                    active
                      ? 'bg-primary-muted text-primary'
                      : 'text-muted hover:text-on-surface hover:bg-surface-card'
                  }`}
                >
                  <span className="material-symbols-outlined text-[18px]">{item.icon}</span>
                  <span>{item.label}</span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-full bg-primary text-on-primary text-[11px] font-bold">
                      {item.badge}
                    </span>
                  )}
                </Link>
              );
            })}
            {isOwner && (
              <Link
                to="/import"
                className={`inline-flex items-center gap-1.5 min-h-[44px] px-3 rounded font-label text-[13px] font-semibold transition-colors ${
                  location.pathname.startsWith('/import')
                    ? 'bg-primary-muted text-primary'
                    : 'text-muted hover:text-on-surface hover:bg-surface-card'
                }`}
              >
                <span className="material-symbols-outlined text-[18px]">upload_file</span>
                <span>Import</span>
              </Link>
            )}
          </nav>
        </div>

        <div className="flex items-center gap-1.5">
          <Link
            to="/account"
            title="My Account"
            className={`inline-flex items-center gap-1.5 min-h-[44px] px-2.5 rounded border font-label text-[11px] font-bold tracking-wider transition-colors ${
              location.pathname.startsWith('/account')
                ? 'bg-primary-muted border-primary text-primary'
                : 'bg-surface-card border-border text-muted hover:text-on-surface'
            }`}
          >
            <span className="material-symbols-outlined text-[16px]">account_circle</span>
            <span className="max-w-[96px] truncate">@{user.username}</span>
            <span className="hidden sm:inline text-[10px] uppercase opacity-75">· {user.role}</span>
          </Link>

          <Link
            to="/biometric"
            aria-label="Gate & Check-ins"
            title="RS9n Gate & Check-ins"
            className={`inline-flex items-center justify-center w-11 h-11 rounded border transition-colors ${
              location.pathname.startsWith('/biometric')
                ? 'bg-primary-muted border-primary text-primary'
                : 'bg-surface-card border-border text-muted hover:text-on-surface'
            }`}
          >
            <span className="material-symbols-outlined text-[20px]">fingerprint</span>
          </Link>

          <Link
            to="/import"
            aria-label="Bulk Import"
            title="Bulk Import (Diary / CSV)"
            className="md:hidden inline-flex items-center justify-center w-11 h-11 rounded bg-surface-card border border-border text-muted hover:text-on-surface"
          >
            <span className="material-symbols-outlined text-[20px]">upload_file</span>
          </Link>

          {isOwner && (
            <Link
              to="/settings"
              aria-label="Settings"
              className={`inline-flex items-center justify-center w-11 h-11 rounded border transition-colors ${
                location.pathname.startsWith('/settings')
                  ? 'bg-primary-muted border-primary text-primary'
                  : 'bg-surface-card border-border text-muted hover:text-on-surface'
              }`}
            >
              <span className="material-symbols-outlined text-[20px]">settings</span>
            </Link>
          )}

          <button
            type="button"
            onClick={onLogout}
            aria-label="Log out"
            title="Log out"
            className="inline-flex items-center justify-center w-11 h-11 rounded bg-surface-card border border-border text-muted hover:text-on-surface"
          >
            <span className="material-symbols-outlined text-[20px]">logout</span>
          </button>
        </div>
      </header>

      <div className="flex-1">{children}</div>

      {/* Floating Action Button (Quick Add Member) */}
      {showFab && (
        <div className="fixed bottom-0 left-1/2 -translate-x-1/2 w-full max-w-[440px] md:max-w-5xl pointer-events-none z-30">
          <button
            type="button"
            onClick={() => navigate('/members/new')}
            aria-label="Quick Add Member"
            className="pointer-events-auto absolute bottom-[84px] md:bottom-6 right-4 w-14 h-14 rounded-full bg-primary text-on-primary flex items-center justify-center shadow-[0_6px_20px_rgba(57,255,20,0.28)] hover:brightness-110 active:scale-95 transition-transform"
          >
            <span className="material-symbols-outlined text-[28px] font-bold">add</span>
          </button>
        </div>
      )}

      {/* Mobile Fixed Bottom Navigation Bar */}
      <nav
        aria-label="Primary navigation"
        className="md:hidden fixed bottom-0 left-1/2 -translate-x-1/2 w-full max-w-[440px] bg-surface-nav border-t border-border z-20"
      >
        <ul className="grid grid-cols-5 min-h-[68px]">
          {navItems.map((item) => {
            const active = item.match(location.pathname);
            return (
              <li key={item.to}>
                <Link
                  to={item.to}
                  aria-current={active ? 'page' : undefined}
                  className={`h-full min-h-[56px] flex flex-col items-center justify-center gap-1 transition-colors ${
                    active ? 'text-primary' : 'text-muted hover:text-on-surface'
                  }`}
                >
                  <span className="relative inline-flex items-center justify-center">
                    <span
                      className="material-symbols-outlined text-[22px]"
                      style={active ? { fontVariationSettings: "'FILL' 1" } : undefined}
                    >
                      {item.icon}
                    </span>
                    {item.badge !== undefined && item.badge > 0 && (
                      <span className="absolute -top-1.5 -right-2.5 inline-flex items-center justify-center min-w-[16px] h-[16px] px-1 rounded-full bg-primary text-on-primary font-label text-[11px] font-bold leading-none">
                        {item.badge}
                      </span>
                    )}
                  </span>
                  <span className="font-label text-[10px] font-bold">{item.label}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </div>
  );
}
