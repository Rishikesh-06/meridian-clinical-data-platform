import { memo, useMemo, useState } from 'react';
import { CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { RQ01Data } from '../api/types';
import { Badge, Eyebrow, Panel, SectionHeader } from '../components/ui';
import { cn, formatNum, formatPct } from '../utils';

export const RQ01ExplorerPage = memo(function RQ01ExplorerPage({ data }: { data: RQ01Data }) {
  const [selectedId, setSelectedId] = useState<string>('final');
  const maxCount = data.stages[0]?.count ?? 1;
  const selectedStage = data.stages.find((s) => s.id === selectedId) ?? data.stages[data.stages.length - 1];

  const sens = data.sensitivity_and_boundaries;
  const sensitivityData = useMemo(
    () => [
      {
        name: 'Primary (> 5.7%, after day)',
        count: data.final_eligible_patients ?? 0,
        color: '#D97706',
      },
      {
        name: 'If ≥ 5.7% (inclusive)',
        count: sens.patients_if_threshold_were_gte_5_7 ?? 0,
        color: '#0D9488',
      },
      {
        name: 'If same-day included',
        count: sens.patients_if_same_day_were_included ?? 0,
        color: '#475569',
      },
    ],
    [data.final_eligible_patients, sens.patients_if_threshold_were_gte_5_7, sens.patients_if_same_day_were_included]
  );

  return (
    <div className="space-y-8 animate-stage">
      <SectionHeader
        eyebrow="Research Question · RQ-01"
        title={data.question}
        description="Every count below is computed live against the de-identified researcher database (clinical_research.duckdb) and independently verified using Pandas."
        action={
          <Badge tone="verified">
            <CheckCircle2 className="w-3.5 h-3.5" />
            DuckDB = Pandas Verified
          </Badge>
        }
      />

      {/* Signature Progressive Cohort Funnel */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <Panel className="lg:col-span-8 p-6 sm:p-8 space-y-5">
          <div className="flex items-center justify-between">
            <div>
              <Eyebrow>Progressive Cohort Selection</Eyebrow>
              <h3 className="font-serif text-xl text-ink-900 mt-1">
                Click any stage to inspect its exact inclusion rule
              </h3>
            </div>
            <span className="font-mono text-xs text-ink-500">
              {data.stages.length} stages
            </span>
          </div>

          <div className="space-y-3 pt-1">
            {data.stages.map((stage, idx) => {
              const count = stage.count ?? 0;
              const prevCount = idx > 0 ? data.stages[idx - 1].count ?? count : count;
              const stepPct = prevCount ? formatPct(count, prevCount) : '100.0%';
              // Visual log-scaled floor so small cohorts (66 vs 3,539) stay readable
              const rawPct = maxCount ? (count / maxCount) * 100 : 0;
              const visualWidth = stage.suppressed ? 18 : Math.max(rawPct, count > 0 ? 10 : 4);
              const isFinal = stage.id === 'final';
              const isSelected = stage.id === selectedId;

              return (
                <button
                  key={stage.id}
                  onClick={() => setSelectedId(stage.id)}
                  className={cn(
                    'w-full text-left p-4 rounded-sm border transition-all animate-stage focus:outline-none focus:ring-2 focus:ring-clinical-500',
                    isSelected
                      ? isFinal
                        ? 'border-finding-500 bg-finding-50/40'
                        : 'border-clinical-600 bg-clinical-50/40'
                      : 'border-line bg-white hover:border-slate-300'
                  )}
                  style={{ animationDelay: `${idx * 65}ms` }}
                >
                  <div className="flex items-center justify-between gap-4 mb-2">
                    <div className="flex items-center gap-3 min-w-0">
                      <span
                        className={cn(
                          'w-6 h-6 rounded-sm font-mono text-[11px] font-semibold flex items-center justify-center shrink-0',
                          isFinal
                            ? 'bg-finding-500 text-white'
                            : 'bg-obsidian-900 text-white'
                        )}
                      >
                        {idx + 1}
                      </span>
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-ink-900 truncate">
                          {stage.label}
                        </p>
                        <p className="text-[11px] text-ink-500 hidden sm:block truncate">
                          {stage.description}
                        </p>
                      </div>
                    </div>

                    <div className="text-right shrink-0">
                      <p
                        className={cn(
                          'font-serif text-xl sm:text-2xl leading-none font-medium font-tabular',
                          isFinal ? 'text-finding-600' : 'text-ink-900'
                        )}
                      >
                        {stage.suppressed ? 'Suppressed' : formatNum(count)}
                      </p>
                      <p className="font-mono text-[10px] text-ink-500 mt-1">
                        {idx === 0 ? 'Baseline' : `${stepPct} of prior`}
                      </p>
                    </div>
                  </div>

                  {/* Proportional Progress Bar */}
                  <div className="h-2.5 w-full bg-slate-100 rounded-sm overflow-hidden">
                    <div
                      className={cn(
                        'h-full rounded-sm animate-bar',
                        isFinal ? 'bg-finding-500' : idx >= 2 ? 'bg-clinical-600' : 'bg-obsidian-800'
                      )}
                      style={{
                        width: `${visualWidth}%`,
                        animationDelay: `${idx * 75 + 100}ms`,
                      }}
                    />
                  </div>
                </button>
              );
            })}
          </div>
        </Panel>

        {/* Stage Inspector + Methodology Panel */}
        <div className="lg:col-span-4 space-y-6">
          <Panel className="p-6 border-t-[3px] border-t-clinical-600 space-y-4">
            <Eyebrow>Selected Stage Detail</Eyebrow>
            <div>
              <h4 className="font-serif text-xl text-ink-900">{selectedStage.label}</h4>
              <p className="font-serif text-4xl font-medium text-ink-900 font-tabular mt-1">
                {selectedStage.suppressed ? 'Suppressed' : formatNum(selectedStage.count)}
              </p>
            </div>
            <p className="text-sm text-ink-700 leading-relaxed">{selectedStage.description}</p>
            <div className="bg-slate-50 border border-line rounded-sm p-3">
              <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-ink-500 mb-1">
                Filter Expression
              </p>
              <code className="font-mono text-xs text-ink-900 break-words">
                {selectedStage.rule}
              </code>
            </div>
          </Panel>

          <Panel className="p-6 space-y-3">
            <Eyebrow>Dual-Engine Verification</Eyebrow>
            <div className="space-y-2 text-xs">
              <div className="flex justify-between py-1.5 border-b border-line">
                <span className="text-ink-500">DuckDB SQL runtime</span>
                <span className="font-mono font-medium text-ink-900">
                  {data.runtimes.duckdb_sql_seconds?.toFixed(3) ?? '—'} s
                </span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-line">
                <span className="text-ink-500">Independent Pandas runtime</span>
                <span className="font-mono font-medium text-ink-900">
                  {data.runtimes.pandas_independent_seconds?.toFixed(3) ?? '—'} s
                </span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-line">
                <span className="text-ink-500">Patient-token set diff</span>
                <span className="font-mono font-semibold text-emerald-700">
                  {data.dual_engine_verification.set_symmetric_difference_size} differences
                </span>
              </div>
              <div className="flex justify-between py-1.5">
                <span className="text-ink-500">Qualifying HbA1c obs</span>
                <span className="font-mono font-medium text-ink-900">
                  {formatNum(data.funnel.qualifying_hba1c_observations)}
                </span>
              </div>
            </div>
          </Panel>
        </div>
      </div>

      {/* Clinical Rules vs Implementation + Sensitivity Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <Panel className="lg:col-span-6 p-6 space-y-4">
          <div className="flex items-center gap-2">
            <Info className="w-4 h-4 text-clinical-600" />
            <Eyebrow>Clinical Rules vs Implementation</Eyebrow>
          </div>
          <div className="divide-y divide-line text-sm">
            {[
              ['Type 2 Diabetes', 'SNOMED CT 44054006 (exact code match, any diagnosis date).'],
              ['HbA1c Laboratory Test', 'LOINC 4548-4, numeric value in canonical % unit.'],
              ['Metformin Initiation', 'Earliest START date across normalized generic ingredient matches (incl. combination drugs).'],
              ['Age Eligibility', 'Exact completed calendar years ≥ 18 on first metformin date (precomputed without exposing birthdates).'],
              ['Strict Threshold', 'Value strictly > 5.7%. Exact 5.7% results are excluded per protocol.'],
              ['Later Calendar Day', 'Observation calendar date strictly > first metformin date (same-day excluded).'],
            ].map(([k, v]) => (
              <div key={k} className="py-2.5 flex flex-col sm:flex-row sm:gap-4">
                <span className="font-medium text-ink-900 sm:w-44 shrink-0">{k}</span>
                <span className="text-ink-500 text-xs sm:text-sm leading-relaxed">{v}</span>
              </div>
            ))}
          </div>
        </Panel>

        <Panel className="lg:col-span-6 p-6 space-y-4">
          <Eyebrow>Sensitivity & Boundary Impact</Eyebrow>
          <h3 className="font-serif text-xl text-ink-900">
            How strict boundary rules shape the cohort
          </h3>
          <div className="h-[220px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={sensitivityData} layout="vertical" margin={{ left: 16, right: 24 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E7EE" horizontal={false} />
                <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} domain={[0, 80]} />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={160}
                  tick={{ fontSize: 11.5, fill: '#374151' }}
                />
                <Tooltip
                  formatter={(v: number) => `${v} patients`}
                  contentStyle={{ borderRadius: '4px', border: '1px solid #E2E7EE', fontSize: '12px' }}
                />
                <Bar dataKey="count" radius={[0, 3, 3, 0]} barSize={26} isAnimationActive={false}>
                  {sensitivityData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="flex items-start gap-2.5 text-xs text-ink-500 bg-slate-50 border border-line rounded-sm p-3">
            <ShieldAlert className="w-4 h-4 text-finding-600 shrink-0 mt-0.5" />
            <span>
              Descriptive observational count only. This synthetic dataset supports cohort characterization, not causal inference regarding metformin efficacy.
            </span>
          </div>
        </Panel>
      </div>
    </div>
  );
});
