import { useEffect, useState } from 'react';
import { ArrowRight, Menu, X } from 'lucide-react';
import { cn } from '../../utils';

const LINKS = [
  { id: 'platform', label: 'Platform' },
  { id: 'research', label: 'Research' },
  { id: 'privacy', label: 'Privacy' },
  { id: 'workspace', label: 'Preview' },
  { id: 'methodology', label: 'Methodology' },
];

export function MeridianLogo({ dark = false }: { dark?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="w-7 h-7 shrink-0" aria-hidden="true">
        <rect width="32" height="32" rx="7" fill="#0D1520" stroke={dark ? '#1F2E42' : '#0D1520'} />
        <circle cx="16" cy="16" r="9.5" stroke="#14B8A6" strokeWidth="1.6" fill="none" />
        <line x1="16" y1="4.5" x2="16" y2="27.5" stroke="#14B8A6" strokeWidth="1.4" />
        <line x1="4.5" y1="16" x2="27.5" y2="16" stroke="#14B8A6" strokeWidth="1.4" opacity="0.4" />
        <circle cx="16" cy="16" r="2.6" fill="#F59E0B" />
      </svg>
      <div className="leading-tight">
        <p className={cn('font-serif text-[19px] tracking-[-0.02em] font-medium', dark ? 'text-white' : 'text-ink-900')}>
          Meridian
        </p>
        <p className={cn('font-mono text-[9px] uppercase tracking-[0.16em]', dark ? 'text-slate-400' : 'text-ink-500')}>
          Clinical Research
        </p>
      </div>
    </div>
  );
}

export function LandingNav({ onEnterWorkspace }: { onEnterWorkspace: () => void }) {
  const [scrolled, setScrolled] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    let ticking = false;
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        setScrolled(window.scrollY > 28);
        ticking = false;
      });
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const scrollTo = (id: string) => {
    setMobileOpen(false);
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <header className="fixed top-0 inset-x-0 z-40 px-4 sm:px-6 pt-3.5 pointer-events-none">
      <div
        className={cn(
          'max-w-[1220px] mx-auto px-4 sm:px-6 flex items-center justify-between gap-6 rounded-xl pointer-events-auto transition-all duration-300',
          scrolled ? 'glass-nav py-2.5' : 'bg-white/75 border border-white/80 shadow-sm py-3'
        )}
      >
        <button
          onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
          className="focus:outline-none focus:ring-2 focus:ring-clinical-500 rounded-sm"
          aria-label="Meridian home"
        >
          <MeridianLogo />
        </button>

        <nav className="hidden md:flex items-center gap-7" aria-label="Landing page navigation">
          {LINKS.map((link) => (
            <button
              key={link.id}
              onClick={() => scrollTo(link.id)}
              className="text-[13px] font-medium text-ink-700 hover:text-obsidian-900 transition-colors"
            >
              {link.label}
            </button>
          ))}
        </nav>

        <div className="hidden md:flex items-center gap-3">
          <button
            onClick={onEnterWorkspace}
            className="inline-flex items-center gap-2 px-4 py-2 bg-obsidian-900 hover:bg-obsidian-800 active:scale-[0.98] text-white text-[13px] font-medium rounded-lg transition-all shadow-sm"
          >
            Explore Workspace
            <ArrowRight className="w-3.5 h-3.5 text-clinical-500" />
          </button>
        </div>

        <button
          onClick={() => setMobileOpen((v) => !v)}
          aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          className="md:hidden p-2 text-ink-900 hover:bg-white/60 rounded-lg"
        >
          {mobileOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
        </button>
      </div>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="md:hidden mt-2 max-w-[1220px] mx-auto glass-nav rounded-xl p-4 space-y-1.5 pointer-events-auto">
          {LINKS.map((link) => (
            <button
              key={link.id}
              onClick={() => scrollTo(link.id)}
              className="block w-full text-left py-2 px-3 rounded-lg text-sm font-medium text-ink-700 hover:bg-white/70 hover:text-obsidian-900"
            >
              {link.label}
            </button>
          ))}
          <button
            onClick={() => {
              setMobileOpen(false);
              onEnterWorkspace();
            }}
            className="mt-2 w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-obsidian-900 text-white text-sm font-medium rounded-lg"
          >
            Explore Workspace
            <ArrowRight className="w-4 h-4 text-clinical-500" />
          </button>
        </div>
      )}
    </header>
  );
}
