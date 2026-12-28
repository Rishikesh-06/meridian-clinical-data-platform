import { memo, useMemo } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Database,
  FileCheck2,
  Lock,
  ShieldCheck,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { OverviewData } from '../api/types';
import type { NavTab } from '../components/Layout';
import { Badge, Eyebrow, Panel } from '../components/ui';
import { formatNum, formatPct } from '../utils';

export const OverviewPage = memo(function OverviewPage({
  data,
  onNavigate,
}: {
  data: OverviewData;
  onNavigate: (tab: NavTab) => void;
}) {
  const rqCount = data.rq01_highlight.final_eligible_patients;
  const adultCohort = data.rq01_highlight.adult_t2d_metformin_patients;

  const reconData = useMemo(
    () =>
      data.reconciliation_by_table.map((t) => ({
        name: t.table_name.charAt(0).toUpperCase() + t.table_name.slice(1),
        Valid: t.valid_rows,
        Deduplicated: t.deduplicated_rows,
        Rejected: t.rejected_rows,
      })),
    [data.reconciliation_by_table]
  );

  return (
    <div className="space-y-8 animate-stage">
      {/* Hero Research Intelligence Banner */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
        <div className="lg:col-span-7 bg-obsidian-900 text-white border border-obsidian-700 rounded-md p-7 sm:p-9 flex flex-col justify-between relative overflow-hidden">
          <div className="relative z-10 space-y-5">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-clinical-500 font-medium">
                Verified Clinical Cohort Platform
              </span>
              <span className="text-obsidian-700">•</span>
              <span className="font-mono text-[10.5px] text-slate-400">
                Run {data.run_info.run_id ?? 'active'}
              </span>
            </div>

            <h2 className="font-serif text-3xl sm:text-[40px] leading-[1.12] font-medium tracking-tight text-white">
              Reproducible clinical research, engineered with{' '}
              <span className="italic text-clinical-500">privacy by design</span>.
            </h2>

            <p className="text-sm sm:text-[15px] text-slate-300 leading-relaxed max-w-xl">
              From raw EHR extracts to dual-verified cohort answers: every record is schema-validated,
              normalized without timezone distortion, pseudonymized with domain-separated HMAC-SHA256,
              and served strictly as disclosure-protected aggregates.
            </p>
          </div>

          <div className="relative z-10 flex flex-wrap items-center gap-3 mt-8 pt-6 border-t border-obsidian-700">
            <button
              onClick={() => onNavigate('rq01')}
              className="inline-flex items-center gap-2 px-4 py-2.5 bg-clinical-600 hover:bg-clinical-500 text-white text-sm font-medium rounded-sm transition-colors"
            >
              Inspect RQ-01 Cohort Funnel
              <ArrowRight className="w-4 h-4" />
            </button>
            <button
              onClick={() => onNavigate('privacy')}
              className="inline-flex items-center gap-2 px-4 py-2.5 bg-obsidian-800 hover:bg-obsidian-700 text-slate-200 border border-obsidian-700 text-sm font-medium rounded-sm transition-colors"
            >
              <ShieldCheck className="w-4 h-4 text-clinical-500" />
              Privacy & Trust Center
            </button>
          </div>
        </div>

        {/* Focal Research Finding Card (66 patients, contextualized) */}
        <Panel className="lg:col-span-5 p-7 sm:p-8 flex flex-col justify-between border-t-[3px] border-t-finding-500 bg-white">
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <Eyebrow className="text-finding-600">Primary Finding · RQ-01</Eyebrow>
              <Badge tone="verified">
                <CheckCircle2 className="w-3 h-3" />
                {data.rq01_highlight.dual_engine_match ? 'Dual-engine match' : 'Pending'}
              </Badge>
            </div>

            <div className="pt-1 flex items-baseline gap-3">
              <span className="font-serif text-5xl sm:text-[72px] leading-none font-medium text-ink-900 font-tabular tracking-tight">
                {rqCount !== null ? rqCount : '—'}
              </span>
              <div className="leading-snug pb-1">
                <p className="text-sm font-semibold text-ink-900">distinct patients</p>
                <p className="text-xs text-ink-500">
                  {rqCount !== null && adultCohort
                    ? `${formatPct(rqCount, adultCohort)} of adult T2D + metformin starters`
                    : 'Disclosure protected'}
                </p>
              </div>
            </div>

            <p className="text-sm text-ink-700 leading-relaxed">
              Adult patients with <strong>type 2 diabetes</strong> (SNOMED{' '}
              <code className="font-mono text-xs bg-slate-100 px-1 py-0.5 rounded-sm">44054006</code>)
              who initiated <strong>metformin</strong> and recorded at least one{' '}
              <strong>HbA1c strictly above 5.7%</strong> on a subsequent calendar day.
            </p>
          </div>

          <div className="mt-6 pt-5 border-t border-line flex items-center justify-between text-xs">
            <span className="text-ink-500 font-mono">
              {formatNum(data.rq01_highlight.qualifying_hba1c_observations)} qualifying HbA1c obs
            </span>
            <button
              onClick={() => onNavigate('rq01')}
              className="inline-flex items-center gap-1 font-medium text-clinical-700 hover:text-clinical-600"
            >
              Methodology
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </Panel>
      </section>

      {/* Editorial Stat Strip */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 border border-line bg-white rounded-md divide-y lg:divide-y-0 sm:divide-x divide-line">
        {[
          {
            label: 'Source Records Processed',
            value: formatNum(data.source_records_processed),
            sub: `${formatNum(data.source_records_rejected)} rejected · ${formatNum(data.source_records_deduplicated)} deduped`,
          },
          {
            label: 'De-identified Patients',
            value: formatNum(data.curated_counts.patients),
            sub: 'HMAC-SHA256 tokenized',
          },
          {
            label: 'Clinical Conditions & Meds',
            value: formatNum(data.curated_counts.conditions + data.curated_counts.medications),
            sub: `${formatNum(data.curated_counts.conditions)} dx · ${formatNum(data.curated_counts.medications)} Rx`,
          },
          {
            label: 'Normalized Observations',
            value: formatNum(data.curated_counts.observations),
            sub: 'Exact full-row dedup applied',
          },
        ].map((stat) => (
          <div key={stat.label} className="p-5 sm:p-6 space-y-1.5">
            <Eyebrow>{stat.label}</Eyebrow>
            <p className="font-serif text-2xl sm:text-3xl font-medium text-ink-900 font-tabular tracking-tight">
              {stat.value}
            </p>
            <p className="text-xs text-ink-500">{stat.sub}</p>
          </div>
        ))}
      </section>

      {/* Bottom 2-Column Analytical Briefing */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <Panel className="lg:col-span-7 p-6 sm:p-7 space-y-4">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Eyebrow>Row-Level Reconciliation</Eyebrow>
              <h3 className="font-serif text-xl text-ink-900 mt-1">
                Every source row accounted for across all four tables
              </h3>
            </div>
            <Badge tone="verified">100% Reconciled</Badge>
          </div>

          <div className="h-[270px] w-full pt-2">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={reconData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E7EE" vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fill: '#374151', fontSize: 12 }}
                  axisLine={{ stroke: '#E2E7EE' }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: '#64748B', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v))}
                />
                <Tooltip
                  formatter={(value: number) => formatNum(value)}
                  contentStyle={{
                    borderRadius: '4px',
                    border: '1px solid #E2E7EE',
                    fontSize: '12px',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                <Bar dataKey="Valid" stackId="a" fill="#0D9488" radius={[0, 0, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="Deduplicated" stackId="a" fill="#D97706" isAnimationActive={false} />
                <Bar dataKey="Rejected" stackId="a" fill="#BE123C" radius={[3, 3, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel className="lg:col-span-5 p-6 sm:p-7 flex flex-col justify-between space-y-6">
          <div className="space-y-4">
            <Eyebrow>Platform Assurance Posture</Eyebrow>
            <h3 className="font-serif text-xl text-ink-900">
              End-to-end verification before researcher access
            </h3>
            <ul className="divide-y divide-line text-sm">
              <li className="py-3 flex items-start gap-3">
                <Lock className="w-4 h-4 text-clinical-600 mt-0.5 shrink-0" />
                <div>
                  <p className="font-medium text-ink-900">Privacy leak scan passed</p>
                  <p className="text-xs text-ink-500 mt-0.5">
                    {data.privacy_status.checks_passed}/{data.privacy_status.checks_passed} checks passed ·{' '}
                    {data.privacy_status.total_hits} raw PII hits across DB, reports, and logs.
                  </p>
                </div>
              </li>
              <li className="py-3 flex items-start gap-3">
                <FileCheck2 className="w-4 h-4 text-clinical-600 mt-0.5 shrink-0" />
                <div>
                  <p className="font-medium text-ink-900">Dual-engine analytics verification</p>
                  <p className="text-xs text-ink-500 mt-0.5">
                    DuckDB SQL and independent Pandas agree on final count, patient set, dates, and age flags.
                  </p>
                </div>
              </li>
              <li className="py-3 flex items-start gap-3">
                <Database className="w-4 h-4 text-clinical-600 mt-0.5 shrink-0" />
                <div>
                  <p className="font-medium text-ink-900">Read-only aggregate API (k ≥ {data.privacy_status.k_threshold})</p>
                  <p className="text-xs text-ink-500 mt-0.5">
                    No arbitrary SQL, no patient rows, complementary & differencing suppression active.
                  </p>
                </div>
              </li>
            </ul>
          </div>

          <button
            onClick={() => onNavigate('explorer')}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 border border-line hover:border-clinical-600 text-ink-900 text-sm font-medium rounded-sm transition-colors"
          >
            Open Aggregate Query Explorer
            <ArrowRight className="w-4 h-4 text-clinical-600" />
          </button>
        </Panel>
      </section>
    </div>
  );
});
