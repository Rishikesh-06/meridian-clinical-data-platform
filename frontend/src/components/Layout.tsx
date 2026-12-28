import React, { useState } from 'react';
import {
  Activity,
  BookOpen,
  Database,
  Filter,
  LayoutDashboard,
  Menu,
  ShieldCheck,
  X,
} from 'lucide-react';
import { cn } from '../utils';

export type NavTab =
  | 'overview'
  | 'rq01'
  | 'quality'
  | 'privacy'
  | 'explorer'
  | 'methodology';

const NAV_ITEMS: Array<{
  id: NavTab;
  label: string;
  sublabel: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: 'overview', label: 'Overview', sublabel: 'Research briefing', icon: LayoutDashboard },
  { id: 'rq01', label: 'RQ-01 Explorer', sublabel: 'Cohort funnel & finding', icon: Filter },
  { id: 'quality', label: 'Data Quality', sublabel: 'Audit & anomalies', icon: Activity },
  { id: 'privacy', label: 'Privacy Center', sublabel: 'Trust & leak scan', icon: ShieldCheck },
  { id: 'explorer', label: 'Query Explorer', sublabel: 'k ≥ 10 aggregates', icon: Database },
  { id: 'methodology', label: 'Methodology', sublabel: 'Rules & governance', icon: BookOpen },
];

function MeridianMark() {
  return (
    <svg viewBox="0 0 32 32" className="w-7 h-7 shrink-0" aria-hidden="true">
      <rect width="32" height="32" rx="6" fill="#152030" stroke="#1F2E42" />
      <circle cx="16" cy="16" r="9.5" stroke="#14B8A6" strokeWidth="1.6" fill="none" />
      <line x1="16" y1="4.5" x2="16" y2="27.5" stroke="#14B8A6" strokeWidth="1.4" />
      <line x1="4.5" y1="16" x2="27.5" y2="16" stroke="#14B8A6" strokeWidth="1.4" opacity="0.4" />
      <circle cx="16" cy="16" r="2.6" fill="#F59E0B" />
    </svg>
  );
}

export function Layout({
  activeTab,
  onSelectTab,
  onGoHome,
  children,
}: {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  onGoHome?: () => void;
  children: React.ReactNode;
}) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const activeItem = NAV_ITEMS.find((n) => n.id === activeTab) ?? NAV_ITEMS[0];

  const handleSelect = (tab: NavTab) => {
    onSelectTab(tab);
    setMobileOpen(false);
    window.scrollTo({ top: 0, behavior: 'auto' });
  };

  return (
    <div className="min-h-screen flex bg-canvas overflow-x-clip">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:flex-col lg:w-64 lg:fixed lg:inset-y-0 bg-obsidian-900 border-r border-obsidian-700 text-slate-300 z-30">
        <div className="flex items-center gap-3 px-6 h-16 border-b border-obsidian-700">
          <button
            onClick={onGoHome}
            className="flex items-center gap-3 text-left focus:outline-none focus:ring-2 focus:ring-clinical-500 rounded-sm"
            aria-label="Back to Meridian landing page"
          >
            <MeridianMark />
            <div className="leading-tight">
              <p className="font-serif text-[19px] text-white tracking-tight font-medium">
                Meridian
              </p>
              <p className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-slate-400">
                Clinical Research
              </p>
            </div>
          </button>
        </div>

        <nav className="flex-1 px-3 py-5 space-y-1" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = item.id === activeTab;
            return (
              <button
                key={item.id}
                onClick={() => handleSelect(item.id)}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'w-full flex items-center gap-3 px-3 py-2.5 rounded-sm text-left transition-colors relative group',
                  active
                    ? 'bg-obsidian-800 text-white'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-obsidian-800/50'
                )}
              >
                {active && (
                  <span
                    className="absolute left-0 top-1.5 bottom-1.5 w-[3px] bg-clinical-500 rounded-r-sm"
                    aria-hidden="true"
                  />
                )}
                <Icon
                  className={cn(
                    'w-4 h-4 shrink-0 transition-colors',
                    active ? 'text-clinical-500' : 'text-slate-500 group-hover:text-slate-300'
                  )}
                />
                <div className="min-w-0">
                  <p className="text-[13px] font-medium leading-tight truncate">
                    {item.label}
                  </p>
                  <p className="text-[11px] text-slate-500 leading-tight mt-0.5 truncate">
                    {item.sublabel}
                  </p>
                </div>
              </button>
            );
          })}
        </nav>

        <div className="px-5 py-4 border-t border-obsidian-700 space-y-2.5">
          {onGoHome && (
            <button
              onClick={onGoHome}
              className="w-full text-left font-mono text-[10.5px] text-clinical-500 hover:text-clinical-100 transition-colors"
            >
              ← Back to Landing Page
            </button>
          )}
          <div className="flex items-center gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-clinical-500" aria-hidden="true" />
            <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-slate-400">
              Aggregate-Only API
            </span>
          </div>
          <p className="text-[11px] text-slate-500 leading-relaxed">
            De-identified synthetic EHR cohort. Minimum cell threshold <span className="font-mono text-slate-300">k ≥ 10</span>.
          </p>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-obsidian-950/60"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative w-72 max-w-[85vw] bg-obsidian-900 border-r border-obsidian-700 flex flex-col">
            <div className="flex items-center justify-between px-5 h-16 border-b border-obsidian-700">
              <button
                onClick={() => {
                  setMobileOpen(false);
                  onGoHome?.();
                }}
                className="flex items-center gap-2.5 text-left focus:outline-none"
                aria-label="Back to Meridian landing page"
              >
                <MeridianMark />
                <span className="font-serif text-lg text-white font-medium">Meridian</span>
              </button>
              <button
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="p-2 min-w-[40px] min-h-[40px] flex items-center justify-center text-slate-400 hover:text-white rounded-sm"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <nav className="p-3 space-y-1 flex-1 overflow-y-auto">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = item.id === activeTab;
                return (
                  <button
                    key={item.id}
                    onClick={() => handleSelect(item.id)}
                    className={cn(
                      'w-full flex items-center gap-3 px-3 py-3 rounded-sm text-left text-sm',
                      active
                        ? 'bg-obsidian-800 text-white border-l-2 border-clinical-500'
                        : 'text-slate-400 hover:text-white'
                    )}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </nav>
            {onGoHome && (
              <div className="px-4 py-3.5 border-t border-obsidian-700">
                <button
                  onClick={() => {
                    setMobileOpen(false);
                    onGoHome();
                  }}
                  className="w-full text-left font-mono text-xs text-clinical-500 hover:text-clinical-100 py-1"
                >
                  ← Back to Landing Page
                </button>
              </div>
            )}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 lg:pl-64 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 h-14 bg-white border-b border-line px-4 sm:px-8 flex items-center justify-between">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden p-2 -ml-2 min-w-[40px] min-h-[40px] flex items-center justify-center text-ink-700 hover:bg-slate-100 rounded-sm"
            >
              <Menu className="w-5 h-5" />
            </button>
            <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-ink-500 hidden sm:inline">
              Workspace
            </span>
            <span className="text-line hidden sm:inline">/</span>
            <h1 className="text-sm font-semibold text-ink-900 truncate">
              {activeItem.label}
            </h1>
          </div>

          <div className="flex items-center gap-3">
            <span className="hidden md:inline-flex items-center gap-1.5 font-mono text-[11px] text-emerald-800 bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 rounded-sm">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-600" />
              Leak scan verified
            </span>
            <span className="font-mono text-[11px] text-ink-500 border border-line px-2 py-0.5 rounded-sm">
              READ-ONLY
            </span>
          </div>
        </header>

        <main className="flex-1 w-full max-w-[1280px] mx-auto px-4 sm:px-8 py-8 sm:py-10">
          {children}
        </main>
      </div>
    </div>
  );
}
