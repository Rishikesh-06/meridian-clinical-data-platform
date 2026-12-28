import { Fragment, memo, useState } from 'react';
import {
  CheckCircle2,
  ChevronRight,
  Database,
  FileCheck2,
  Filter,
  Lock,
  Sparkles,
} from 'lucide-react';
import { cn } from '../../utils';

const STAGES = [
  {
    num: '01',
    id: 'ingest',
    title: 'Ingest',
    short: 'Validate four raw CSV extracts into staging.',
    meta: '4 CSVs · raw strings',
    icon: Database,
    detail:
      'Reads patients, conditions, medications, and observations strictly as raw strings so sentinel values (like literal "null") are never silently corrupted. Every row is reconciled as valid, rejected, or deduplicated.',
    specs: [
      '1,891,032 source rows accounted for',
      '70 STOP_BEFORE_START rejections logged',
      '1,249 exact full-row observation duplicates removed',
    ],
  },
  {
    num: '02',
    id: 'normalize',
    title: 'Normalize',
    short: 'Standardize dates, drugs, and lab units.',
    meta: 'Dates · RxNorm · UCUM',
    icon: Sparkles,
    isCore: true,
    detail:
      'Preserves literal YYYY-MM-DD calendar dates without timezone drift, parses 164 verbose RxNorm strings into 131 generic ingredients, maps unambiguous UCUM synonyms, and flags Globulin 10834-0 ambiguity honestly instead of guessing a 10× conversion.',
    specs: [
      'Zero timezone shift on calendar dates',
      'Combo-drug generic ingredient matching ready',
      '12,773 Globulin g/L rows preserved & flagged',
    ],
  },
  {
    num: '03',
    id: 'deidentify',
    title: 'De-identify',
    short: 'Domain-separated HMAC-SHA256 tokens.',
    meta: '256-bit · split DBs',
    icon: Lock,
    detail:
      'Drops 20 direct/quasi-identifier patient columns and 3 exact medication cost floats. Replaces IDs with full 256-bit HMAC-SHA256 tokens (PAT_, ENC_, PAY_) and physically separates clinical_research.duckdb from private_audit.duckdb.',
    specs: [
      'Zero collisions across 228,192 distinct tokens',
      '26 / 26 automated leak checks passed (0 hits)',
      'Optional deterministic --date-shift verified',
    ],
  },
  {
    num: '04',
    id: 'verify',
    title: 'Verify',
    short: 'Independent DuckDB SQL & Pandas engines.',
    meta: 'Dual-engine · 0 diff',
    icon: FileCheck2,
    detail:
      'Executes the exact RQ-01 clinical specification independently in DuckDB SQL and pure Pandas. Compares final counts, eligible patient-token sets, intermediate funnel steps, first metformin dates, and age-eligibility flags.',
    specs: [
      'Final count match: 66 = 66',
      'Symmetric difference: 0 tokens',
      '14 synthetic edge cases verified',
    ],
  },
  {
    num: '05',
    id: 'query',
    title: 'Query',
    short: 'Aggregate-only FastAPI with k ≥ 10 guard.',
    meta: 'Read-only · k ≥ 10',
    icon: Filter,
    detail:
      'Serves read-only parameterized aggregates through Pydantic v2 validation (extra="forbid"). Enforces uniform zero-vs-small-cell suppression, complementary suppression on grouped buckets, and overlapping-query differencing protection.',
    specs: [
      'No arbitrary SQL or individual rows',
      'Rare codes (< 10 patients) hidden from catalog',
      'Strict CORS & sanitized session headers',
    ],
  },
];

export const InteractivePipeline = memo(function InteractivePipeline() {
  const [activeId, setActiveId] = useState<string | null>(null);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const activeIdx = activeId ? STAGES.findIndex((s) => s.id === activeId) : -1;
  const current = activeIdx >= 0 ? STAGES[activeIdx] : null;
  const CurrentIcon = current ? current.icon : null;

  return (
    <div
      className="rounded-[22px] p-4 sm:p-6 lg:p-7 space-y-6 contain-paint border border-[#DCE7E4]"
      style={{
        background:
          'linear-gradient(150deg, #F3F8F6 0%, #F7FAF9 50%, #F2F7F6 100%)',
      }}
    >
      {/* Five-step horizontal pipeline with centered directional connectors */}
      <div className="flex flex-col lg:flex-row lg:items-stretch gap-3 lg:gap-0">
        {STAGES.map((stage, idx) => {
          const Icon = stage.icon;
          const active = stage.id === activeId;
          const connectorHighlighted =
            hoveredIdx !== null
              ? idx === hoveredIdx || idx + 1 === hoveredIdx
              : activeIdx > idx;

          return (
            <Fragment key={stage.id}>
              <button
                type="button"
                onClick={() =>
                  setActiveId((prev) => (prev === stage.id ? null : stage.id))
                }
                onMouseEnter={() => setHoveredIdx(idx)}
                onMouseLeave={() => setHoveredIdx(null)}
                aria-pressed={active}
                className={cn(
                  'group relative lg:flex-1 min-w-0 text-left rounded-[18px] p-6 flex flex-col justify-between transition-all duration-200 focus:outline-none hover:-translate-y-0.5',
                  active
                    ? 'shadow-[0_10px_28px_-14px_rgba(16,185,129,0.28),0_2px_8px_-2px_rgba(15,23,42,0.06)]'
                    : 'bg-white/95 border border-[#E2E8F0] shadow-[0_4px_16px_-10px_rgba(15,23,42,0.08)] hover:border-slate-300 hover:shadow-[0_10px_24px_-12px_rgba(15,23,42,0.12)]'
                )}
                style={
                  active
                    ? {
                        border: '1.5px solid transparent',
                        backgroundImage:
                          'linear-gradient(160deg, #F0FBF6 0%, #FAFEFC 58%, #FFFFFF 100%), linear-gradient(135deg, #10B981 0%, #34D399 45%, #0D9488 100%)',
                        backgroundOrigin: 'border-box',
                        backgroundClip: 'padding-box, border-box',
                      }
                    : undefined
                }
              >
                <div className="space-y-4">
                  {/* Top Row: Icon container + step number */}
                  <div className="flex items-start justify-between gap-2">
                    <span
                      className={cn(
                        'w-10 h-10 rounded-xl flex items-center justify-center border transition-colors shrink-0',
                        active
                          ? 'bg-emerald-50 border-emerald-200/90 text-emerald-700'
                          : 'bg-[#F4F7F6] border-[#E2E8F0] text-slate-600 group-hover:bg-slate-100/80'
                      )}
                    >
                      <Icon className="w-[18px] h-[18px]" strokeWidth={1.75} />
                    </span>

                    <div className="flex flex-col items-end gap-1.5">
                      <span
                        className={cn(
                          'font-mono text-[11px] font-medium tracking-[0.14em] font-tabular',
                          active ? 'text-emerald-700' : 'text-slate-400'
                        )}
                      >
                        {stage.num}
                      </span>
                      {stage.isCore && (
                        <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-slate-100/90 border border-slate-200 font-mono text-[9px] font-medium tracking-[0.09em] text-slate-500 whitespace-nowrap">
                          CORE STAGE
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Title & concise description */}
                  <div className="space-y-1.5">
                    <h3 className="font-serif text-[20px] leading-snug tracking-[-0.015em] font-medium text-[#0F172A]">
                      {stage.title}
                    </h3>
                    <p className="text-[12.5px] leading-[1.5] text-slate-600 line-clamp-2">
                      {stage.short}
                    </p>
                  </div>
                </div>

                {/* Consistent bottom baseline metadata */}
                <div className="pt-4 mt-4 border-t border-slate-100 flex items-center justify-between gap-2">
                  <span className="font-mono text-[10px] text-slate-500 truncate">
                    {stage.meta}
                  </span>
                  <span
                    className={cn(
                      'w-1.5 h-1.5 rounded-full shrink-0 transition-colors',
                      active ? 'bg-emerald-600' : 'bg-slate-200'
                    )}
                    aria-hidden="true"
                  />
                </div>
              </button>

              {/* Centered flow connector between cards on desktop */}
              {idx < STAGES.length - 1 && (
                <div
                  className="hidden lg:flex items-center justify-center w-7 shrink-0 px-0.5"
                  aria-hidden="true"
                >
                  <span
                    className={cn(
                      'h-[1px] flex-1 transition-colors duration-200',
                      connectorHighlighted ? 'bg-emerald-500/70' : 'bg-[#CBDAD5]'
                    )}
                  />
                  <ChevronRight
                    className={cn(
                      'w-3.5 h-3.5 -ml-1 shrink-0 transition-colors duration-200',
                      connectorHighlighted ? 'text-emerald-600' : 'text-[#8FA8A0]'
                    )}
                    strokeWidth={2}
                  />
                </div>
              )}
            </Fragment>
          );
        })}
      </div>

      {/* Selected stage detail panel (strictly driven by user click) */}
      {current && CurrentIcon ? (
        <div className="bg-white/95 border border-[#E2E8F0] rounded-[18px] p-6 sm:p-7 shadow-[0_6px_22px_-14px_rgba(15,23,42,0.09)] grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div className="lg:col-span-7 space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-emerald-700 font-semibold">
                Stage {current.num} · {current.title}
              </span>
              {current.isCore && (
                <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200/80 font-mono text-[9px] font-semibold tracking-[0.08em] text-emerald-800">
                  CORE STAGE
                </span>
              )}
            </div>
            <h3 className="font-serif text-2xl sm:text-[26px] tracking-[-0.02em] text-[#0F172A] font-medium flex items-center gap-2.5">
              <CurrentIcon className="w-5 h-5 text-emerald-700 shrink-0" strokeWidth={1.75} />
              How {current.title.toLowerCase()} works in Meridian
            </h3>
            <p className="text-[13.5px] text-slate-600 leading-relaxed">{current.detail}</p>
          </div>

          <div className="lg:col-span-5 bg-[#F4F9F7] border border-[#DCE8E4] rounded-xl p-5 space-y-2.5">
            <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-slate-500">
              Verified Implementation Facts
            </p>
            {current.specs.map((spec) => (
              <div key={spec} className="flex items-start gap-2.5 text-xs text-slate-700">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" strokeWidth={2} />
                <span>{spec}</span>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="bg-white/70 border border-dashed border-[#CBDAD5] rounded-[18px] px-6 py-4 text-center">
          <p className="font-mono text-[11px] text-slate-500">
            Select any stage above to inspect its implementation details and verified metrics.
          </p>
        </div>
      )}
    </div>
  );
});
