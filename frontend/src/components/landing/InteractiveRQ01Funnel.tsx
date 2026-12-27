import { memo, useState } from 'react';
import { ArrowRight, CheckCircle2 } from 'lucide-react';
import type { RQ01Data } from '../../api/types';
import { cn, formatNum, formatPct } from '../../utils';

export const InteractiveRQ01Funnel = memo(function InteractiveRQ01Funnel({
  rq01,
  onOpenExplorer,
}: {
  rq01: RQ01Data;
  onOpenExplorer: () => void;
}) {
  const [selectedIdx, setSelectedIdx] = useState(rq01.stages.length - 1);
  const maxVal = rq01.stages[0]?.count ?? 1;
  const activeStage = rq01.stages[selectedIdx] ?? rq01.stages[rq01.stages.length - 1];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-7 items-start contain-paint">
      {/* Left High-Contrast Obsidian Anchor Card */}
      <div className="lg:col-span-5 space-y-4">
        <div className="bg-obsidian-900 text-white border border-white/10 rounded-xl p-7 sm:p-9 shadow-[0_24px_50px_-22px_rgba(13,21,32,0.45)] space-y-5 relative overflow-hidden">
          <div className="absolute inset-0 dark-grid opacity-45 pointer-events-none" />
          <div className="relative z-10 space-y-5">
            <div className="inline-flex items-center gap-2 font-mono text-[10.5px] uppercase tracking-[0.14em] text-emerald-400">
              <CheckCircle2 className="w-3.5 h-3.5" />
              Dual-Engine Verified
            </div>

            <div className="flex items-baseline gap-4">
              <span className="font-serif text-7xl sm:text-[88px] leading-none font-medium text-finding-500 font-tabular tracking-[-0.03em]">
                {rq01.final_eligible_patients ?? '—'}
              </span>
              <div>
                <p className="text-base font-semibold text-white">distinct patients</p>
                <p className="text-xs text-slate-400 mt-0.5">
                  {rq01.final_eligible_patients !== null && rq01.funnel.adult_t2d_metformin_patients
                    ? `${formatPct(rq01.final_eligible_patients, rq01.funnel.adult_t2d_metformin_patients)} of adult starters`
                    : 'Suppressed'}
                </p>
              </div>
            </div>

            <p className="text-sm text-slate-300 leading-relaxed">
              Adults with type 2 diabetes who initiated metformin and recorded at least one HbA1c result strictly above <span className="font-mono text-white">5.7%</span> on a subsequent calendar day.
            </p>

            <div className="pt-4 border-t border-white/10 grid grid-cols-2 gap-4 text-xs font-mono">
              <div>
                <p className="text-slate-500 text-[10px] uppercase">Symmetric Diff</p>
                <p className="text-emerald-400 font-semibold mt-0.5">
                  {rq01.dual_engine_verification.set_symmetric_difference_size} tokens
                </p>
              </div>
              <div>
                <p className="text-slate-500 text-[10px] uppercase">Engines</p>
                <p className="text-slate-200 font-medium mt-0.5">DuckDB = Pandas</p>
              </div>
            </div>
          </div>
        </div>

        <button
          onClick={onOpenExplorer}
          className="w-full inline-flex items-center justify-center gap-2 px-5 py-3 glass-panel hover:bg-white text-ink-900 text-sm font-medium rounded-xl transition-all active:scale-[0.985]"
        >
          Open Full RQ-01 Explorer
          <ArrowRight className="w-4 h-4 text-clinical-600" />
        </button>
      </div>

      {/* Right Glass Cohort Funnel */}
      <div className="lg:col-span-7 glass-panel rounded-xl p-6 sm:p-8 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-slate-200/70">
          <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-ink-500">
            Interactive Cohort Progression
          </p>
          <span className="font-mono text-[10.5px] text-ink-400">
            Click any stage to inspect its rule
          </span>
        </div>

        <div className="space-y-2.5">
          {rq01.stages.map((stage, idx) => {
            const count = stage.count ?? 0;
            const pctOfMax = maxVal ? (count / maxVal) * 100 : 0;
            const visualW = Math.max(pctOfMax, 8);
            const isSelected = idx === selectedIdx;
            const isFinal = stage.id === 'final';

            return (
              <button
                key={stage.id}
                onClick={() => setSelectedIdx(idx)}
                className={cn(
                  'w-full text-left px-4 py-3 rounded-lg border transition-all duration-200 active:scale-[0.99]',
                  isSelected
                    ? isFinal
                      ? 'border-finding-500/80 bg-finding-50/70 shadow-sm'
                      : 'border-clinical-600/70 bg-clinical-50/70 shadow-sm'
                    : 'border-white/80 bg-white/60 hover:bg-white/90 hover:border-slate-200'
                )}
              >
                <div className="flex items-center justify-between gap-3 mb-1.5">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span
                      className={cn(
                        'font-mono text-[10px] font-semibold w-5 h-5 rounded-md flex items-center justify-center shrink-0',
                        isFinal ? 'bg-finding-500 text-white' : 'bg-obsidian-900 text-white'
                      )}
                    >
                      {idx + 1}
                    </span>
                    <span className="text-sm font-medium text-ink-900 truncate">
                      {stage.label}
                    </span>
                  </div>
                  <span
                    className={cn(
                      'font-serif text-xl font-medium font-tabular',
                      isFinal ? 'text-finding-600' : 'text-ink-900'
                    )}
                  >
                    {stage.suppressed ? 'Suppressed' : formatNum(count)}
                  </span>
                </div>
                <div className="h-2 w-full bg-slate-200/60 rounded-full overflow-hidden">
                  <div
                    className={cn(
                      'h-full rounded-full transition-all duration-500',
                      isFinal ? 'bg-finding-500' : idx >= 2 ? 'bg-clinical-600' : 'bg-obsidian-800'
                    )}
                    style={{ width: `${visualW}%` }}
                  />
                </div>
              </button>
            );
          })}
        </div>

        <div className="p-4 bg-white/80 border border-slate-200/70 rounded-lg space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[10.5px] uppercase tracking-[0.1em] text-clinical-700 font-semibold">
              {activeStage.label}
            </span>
            <code className="font-mono text-[10.5px] text-ink-700 bg-slate-50 border border-slate-200/80 px-2 py-0.5 rounded-md">
              {activeStage.rule}
            </code>
          </div>
          <p className="text-xs text-ink-500 leading-relaxed">{activeStage.description}</p>
        </div>
      </div>
    </div>
  );
});
