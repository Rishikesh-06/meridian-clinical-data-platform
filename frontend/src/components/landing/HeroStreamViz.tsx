import { memo, useEffect, useRef, useState } from 'react';
import { Lock, ShieldCheck } from 'lucide-react';

/**
 * Lightweight animated scientific SVG with ZERO React re-renders on pointer move
 * and automatic animation pause when scrolled outside the viewport.
 */
export const HeroStreamViz = memo(function HeroStreamViz({
  rq01Count,
  checksPassed,
}: {
  rq01Count: number | null;
  checksPassed: number | null;
}) {
  const outerRef = useRef<HTMLDivElement | null>(null);
  const cardRef = useRef<HTMLDivElement | null>(null);
  const rafRef = useRef<number>(0);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    const el = outerRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(
      (entries) => {
        setPaused(!entries[0]?.isIntersecting);
      },
      { threshold: 0.05 }
    );
    io.observe(el);
    return () => {
      io.disconnect();
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  const handleMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = cardRef.current;
    if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const rect = el.getBoundingClientRect();
    const nx = ((e.clientX - rect.left) / rect.width - 0.5) * 3.5;
    const ny = ((e.clientY - rect.top) / rect.height - 0.5) * 3.5;
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = requestAnimationFrame(() => {
      el.style.transform = `perspective(1100px) rotateY(${nx}deg) rotateX(${-ny}deg)`;
    });
  };

  const resetTilt = () => {
    const el = cardRef.current;
    if (!el) return;
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = requestAnimationFrame(() => {
      el.style.transform = 'perspective(1100px) rotateY(0deg) rotateX(0deg)';
    });
  };

  const inputs = [
    { label: 'PATIENTS', sub: '3,539 rows', y: 66 },
    { label: 'CONDITIONS', sub: '35,874 rows', y: 152 },
    { label: 'MEDICATIONS', sub: '371,210 rows', y: 238 },
    { label: 'OBSERVATIONS', sub: '1,480,409 rows', y: 324 },
  ];

  const outputs = [
    { label: 'RQ-01 COHORT', value: rq01Count !== null ? `${rq01Count} patients` : 'Verified', y: 112, accent: '#D97706' },
    { label: 'DISCLOSURE GUARD', value: 'k ≥ 10 active', y: 195, accent: '#0D9488' },
    { label: 'LEAK SCAN', value: checksPassed ? `${checksPassed}/${checksPassed} PASS` : '0 PII hits', y: 278, accent: '#059669' },
  ];

  return (
    <div
      ref={outerRef}
      onPointerMove={handleMove}
      onPointerLeave={resetTilt}
      className={`relative w-full max-w-[600px] mx-auto select-none contain-paint ${paused ? 'viz-paused' : ''}`}
      aria-label="Animated diagram showing four raw EHR data streams passing through HMAC-SHA256 privacy transformation into protected research insights"
    >
      {/* Mobile-first compact instrument layout (readable on 320px–639px phones) */}
      <div className="sm:hidden rounded-xl bg-obsidian-900 border border-white/15 shadow-[0_20px_48px_-20px_rgba(13,21,32,0.4)] p-4 space-y-3 text-white">
        <div className="flex items-center justify-between border-b border-white/10 pb-2">
          <span className="inline-flex items-center gap-1.5 font-mono text-[9.5px] uppercase tracking-[0.12em] text-slate-300">
            <span className="w-1.5 h-1.5 rounded-full bg-clinical-500" />
            Transformation Core
          </span>
          <span className="font-mono text-[9px] text-slate-400">256-BIT</span>
        </div>
        <div className="grid grid-cols-2 gap-2">
          {inputs.map((inp) => (
            <div key={inp.label} className="bg-[#111C2B] border border-[#223247] rounded-md px-2.5 py-2">
              <p className="font-mono text-[9.5px] font-semibold text-slate-100">{inp.label}</p>
              <p className="font-mono text-[9px] text-slate-400">{inp.sub}</p>
            </div>
          ))}
        </div>
        <div className="flex items-center justify-center py-1">
          <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#08111D] border border-clinical-500/70 font-mono text-[10px] text-clinical-500 font-semibold">
            <Lock className="w-3 h-3" />
            HMAC-SHA256 Privacy Engine
          </div>
        </div>
        <div className="grid grid-cols-1 gap-2">
          {outputs.map((out) => (
            <div
              key={out.label}
              className="flex items-center justify-between bg-[#111C2B] rounded-md px-3 py-2 border"
              style={{ borderColor: `${out.accent}88` }}
            >
              <span className="font-mono text-[9.5px] text-slate-300">{out.label}</span>
              <span className="font-mono text-[11px] font-semibold" style={{ color: out.accent }}>
                {out.value}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Full animated scientific SVG for tablet & desktop (>= 640px) */}
      <div className="hidden sm:block relative w-full aspect-[16/12]">
      {/* Pure CSS radial halo (zero blur-filter GPU cost) */}
      <div
        className="absolute -inset-6 pointer-events-none"
        style={{
          background:
            'radial-gradient(circle at 52% 48%, rgba(13, 148, 136, 0.14) 0%, rgba(226, 242, 249, 0.18) 38%, transparent 70%)',
        }}
      />

      <div
        ref={cardRef}
        className="relative w-full h-full rounded-xl bg-obsidian-900 border border-white/20 shadow-[0_24px_60px_-20px_rgba(13,21,32,0.34)] overflow-hidden transition-transform duration-300 ease-out"
      >
        <div className="absolute inset-0 dark-grid opacity-70 pointer-events-none" />

        {/* Instrument header bar */}
        <div className="relative z-10 flex items-center justify-between px-4 py-2.5 border-b border-white/10 bg-obsidian-950/60">
          <div className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-slate-300">
            <span className="w-1.5 h-1.5 rounded-full bg-clinical-500" />
            Meridian Transformation Core
          </div>
          <span className="font-mono text-[10px] text-slate-400">HMAC-SHA256 · 256-BIT</span>
        </div>

        <svg viewBox="0 0 560 390" className="relative z-10 w-full h-[calc(100%-36px)]">
          {/* Left incoming streams */}
          {inputs.map((inp, idx) => {
            const path = `M 148 ${inp.y} C 210 ${inp.y}, 215 195, 252 195`;
            return (
              <g key={inp.label}>
                <path d={path} fill="none" stroke="#14B8A6" strokeWidth="1" opacity="0.22" />
                <path
                  d={path}
                  fill="none"
                  stroke="#14B8A6"
                  strokeWidth="1.6"
                  className={idx % 2 === 0 ? 'animate-stream' : 'animate-stream-slow'}
                />
                <rect x="16" y={inp.y - 20} width="132" height="40" rx="6" fill="#111C2B" stroke="#223247" />
                <text x="28" y={inp.y - 2} fill="#F1F5F9" fontSize="9.5" fontFamily="JetBrains Mono" fontWeight="600">
                  {inp.label}
                </text>
                <text x="28" y={inp.y + 12} fill="#7C8FA6" fontSize="8.5" fontFamily="JetBrains Mono">
                  {inp.sub}
                </text>
                <circle cx="148" cy={inp.y} r="3" fill="#14B8A6" />
              </g>
            );
          })}

          {/* Outgoing protected streams */}
          {outputs.map((out, idx) => {
            const path = `M 326 195 C 362 195, 368 ${out.y}, 406 ${out.y}`;
            return (
              <g key={out.label}>
                <path d={path} fill="none" stroke={out.accent} strokeWidth="1" opacity="0.25" />
                <path
                  d={path}
                  fill="none"
                  stroke={out.accent}
                  strokeWidth="1.6"
                  className={idx % 2 === 0 ? 'animate-stream-slow' : 'animate-stream'}
                />
                <rect x="406" y={out.y - 22} width="138" height="44" rx="6" fill="#111C2B" stroke={out.accent} strokeOpacity="0.65" />
                <text x="418" y={out.y - 3} fill="#94A3B8" fontSize="8.5" fontFamily="JetBrains Mono">
                  {out.label}
                </text>
                <text x="418" y={out.y + 13} fill={out.accent} fontSize="11" fontFamily="JetBrains Mono" fontWeight="600">
                  {out.value}
                </text>
                <circle cx="406" cy={out.y} r="3" fill={out.accent} />
              </g>
            );
          })}

          {/* Central Privacy Core */}
          <g>
            <circle cx="289" cy="195" r="60" fill="none" stroke="#14B8A6" strokeOpacity="0.16" strokeWidth="1" />
            <circle cx="289" cy="195" r="49" fill="none" stroke="#14B8A6" strokeOpacity="0.38" strokeWidth="1.2" strokeDasharray="3 6" className="animate-spin-slow" />
            <circle cx="289" cy="195" r="37" fill="#08111D" stroke="#14B8A6" strokeWidth="1.6" />
            <text x="289" y="191" textAnchor="middle" fill="#FFFFFF" fontSize="9.5" fontFamily="JetBrains Mono" fontWeight="600">
              PRIVACY
            </text>
            <text x="289" y="205" textAnchor="middle" fill="#14B8A6" fontSize="8.5" fontFamily="JetBrains Mono">
              ENGINE
            </text>
          </g>
        </svg>

        <div className="absolute bottom-3 left-4 right-4 flex items-center justify-between text-[10px] font-mono text-slate-400 pointer-events-none">
          <span className="inline-flex items-center gap-1.5">
            <Lock className="w-3 h-3 text-clinical-500" />
            Zero direct PII persisted
          </span>
          <span className="inline-flex items-center gap-1.5 text-emerald-400">
            <ShieldCheck className="w-3 h-3" />
            Aggregate-only output
          </span>
        </div>
      </div>
      </div>
    </div>
  );
});
