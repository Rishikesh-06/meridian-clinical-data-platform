import { memo, useState } from 'react';
import { CheckCircle2, Database, FileCheck2, Filter, Lock, Sparkles } from 'lucide-react';
import { cn } from '../../utils';

const STAGES = [
  {
    num: '01',
    id: 'ingest',
    title: 'Ingest',
    short: 'Validate four raw CSV extracts into staging.',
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
    icon: Sparkles,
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
  const [activeIdx, setActiveIdx] = useState(2);
  const current = STAGES[activeIdx];
  const CurrentIcon = current.icon;

  return (
    <div className="space-y-6 contain-paint">
      <div className="relative grid grid-cols-1 lg:grid-cols-5 gap-3">
        <div
          className="hidden lg:block absolute top-11 left-[10%] right-[10%] h-[1px] bg-slate-200/80 z-0"
          aria-hidden="true"
        />

        {STAGES.map((stage, idx) => {
          const Icon = stage.icon;
          const active = idx === activeIdx;
          const completed = idx < activeIdx;
          return (
            <button
              key={stage.id}
              onClick={() => setActiveIdx(idx)}
              className={cn(
                'relative z-10 text-left p-5 rounded-xl border transition-all duration-200 active:scale-[0.985] focus:outline-none focus:ring-2 focus:ring-clinical-500',
                active
                  ? 'bg-obsidian-900 border-obsidian-900 text-white shadow-[0_14px_30px_-14px_rgba(13,21,32,0.4)]'
                  : 'glass-subtle text-ink-900 hover:border-clinical-600/60 hover:bg-white/80'
              )}
            >
              <div className="flex items-center justify-between mb-3">
                <span
                  className={cn(
                    'w-9 h-9 rounded-lg flex items-center justify-center border transition-colors',
                    active
                      ? 'bg-clinical-600 border-clinical-500 text-white'
                      : completed
                        ? 'bg-clinical-50 border-clinical-100 text-clinical-700'
                        : 'bg-white/80 border-slate-200/80 text-ink-500'
                  )}
                >
                  <Icon className="w-4 h-4" />
                </span>
                <span
                  className={cn(
                    'font-mono text-xs font-semibold',
                    active ? 'text-clinical-500' : 'text-ink-400'
                  )}
                >
                  {stage.num}
                </span>
              </div>
              <p className="font-serif text-[19px] tracking-[-0.015em] font-medium leading-tight">
                {stage.title}
              </p>
              <p
                className={cn(
                  'text-xs mt-1.5 leading-relaxed',
                  active ? 'text-slate-300' : 'text-ink-500'
                )}
              >
                {stage.short}
              </p>
            </button>
          );
        })}
      </div>

      {/* Frosted Glass Detail Panel */}
      <div className="glass-panel rounded-xl p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
        <div className="lg:col-span-7 space-y-3">
          <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-clinical-700 font-semibold">
            Stage {current.num} · {current.title}
          </p>
          <h3 className="font-serif text-2xl sm:text-[28px] tracking-[-0.02em] text-ink-900 font-medium flex items-center gap-2.5">
            <CurrentIcon className="w-5 h-5 text-clinical-600 shrink-0" />
            How {current.title.toLowerCase()} works in Meridian
          </h3>
          <p className="text-sm text-ink-700 leading-relaxed">{current.detail}</p>
        </div>

        <div className="lg:col-span-5 bg-white/75 border border-slate-200/80 rounded-lg p-5 space-y-2.5">
          <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-ink-500">
            Verified Implementation Facts
          </p>
          {current.specs.map((spec) => (
            <div key={spec} className="flex items-start gap-2.5 text-xs text-ink-700">
              <CheckCircle2 className="w-3.5 h-3.5 text-clinical-600 shrink-0 mt-0.5" />
              <span>{spec}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
});
