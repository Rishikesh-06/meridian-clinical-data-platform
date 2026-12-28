import { memo, useMemo } from 'react';
import { AlertTriangle, CheckCircle2 } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { DataQualityData } from '../api/types';
import { Badge, Eyebrow, Panel, SectionHeader } from '../components/ui';
import { formatNum } from '../utils';

export const DataQualityPage = memo(function DataQualityPage({ data }: { data: DataQualityData }) {
  const ing = data.ingestion_summary;
  const glob = data.data_quality.laboratory_normalization?.globulin_10834_0_anomaly;
  const unitStatuses = data.data_quality.laboratory_normalization?.unit_status_counts ?? {};
  const postDeath = data.data_quality.post_death_summary ?? {};
  const drugNorm = data.data_quality.drug_normalization;

  const unitChart = useMemo(
    () =>
      Object.entries(unitStatuses).map(([status, count]) => ({
        name: status.replace(/_/g, ' '),
        count,
      })),
    [unitStatuses]
  );

  return (
    <div className="space-y-8 animate-stage">
      <SectionHeader
        eyebrow="Data Quality Intelligence"
        title="Transparent auditability with zero silent drops"
        description="Every malformed, duplicate, or out-of-order record is explicitly classified, reconciled, and logged in the private audit ledger."
        action={
          <Badge tone={ing.all_tables_reconciled ? 'verified' : 'warning'}>
            <CheckCircle2 className="w-3.5 h-3.5" />
            {ing.all_tables_reconciled ? 'All tables reconciled' : 'Check reconciliation'}
          </Badge>
        }
      />

      {/* Top Reconciliation Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 border border-line bg-white rounded-md divide-y lg:divide-y-0 sm:divide-x divide-line">
        {[
          { label: 'Source Rows', value: formatNum(ing.total_source_rows), note: 'Read-only raw CSVs' },
          { label: 'Valid Curated', value: formatNum(ing.total_valid_rows), note: 'Passed all rules' },
          { label: 'Exact Duplicates', value: formatNum(ing.total_deduplicated_rows), note: 'First copy kept' },
          { label: 'Rejected Rows', value: formatNum(ing.total_rejected_rows), note: 'STOP_BEFORE_START' },
        ].map((item) => (
          <div key={item.label} className="p-5 sm:p-6 space-y-1">
            <Eyebrow>{item.label}</Eyebrow>
            <p className="font-serif text-3xl font-medium text-ink-900 font-tabular">{item.value}</p>
            <p className="text-xs text-ink-500">{item.note}</p>
          </div>
        ))}
      </div>

      {/* Globulin Anomaly Callout + Unit Normalization */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <Panel className="lg:col-span-5 p-6 sm:p-7 border-l-[3px] border-l-finding-500 space-y-4">
          <div className="flex items-center gap-2 text-finding-600">
            <AlertTriangle className="w-4 h-4" />
            <Eyebrow className="text-finding-600">Scientific Integrity Flag · LOINC 10834-0</Eyebrow>
          </div>
          <h3 className="font-serif text-xl text-ink-900">
            Globulin unit label uncertainty preserved honestly
          </h3>
          <p className="text-sm text-ink-700 leading-relaxed">
            {glob?.note ??
              'Rows labeled g/L show values between 2.0 and 3.5 — consistent with physiological g/dL. Rather than fabricating a 10× conversion, values are preserved untouched and flagged for transparency.'}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-t border-line mt-2">
              <thead>
                <tr className="text-left text-ink-500 font-mono">
                  <th className="py-2 pr-3">Unit</th>
                  <th className="py-2 pr-3">Rows</th>
                  <th className="py-2 pr-3">Range</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {(glob?.breakdown ?? []).map((row) => (
                  <tr key={row.unit_raw}>
                    <td className="py-2 pr-3 font-mono font-semibold text-ink-900">{row.unit_raw}</td>
                    <td className="py-2 pr-3 font-tabular">{formatNum(row.rows)}</td>
                    <td className="py-2 pr-3 font-mono text-ink-700">
                      {row.min}–{row.max}
                    </td>
                    <td className="py-2">
                      <Badge tone={row.unit_status === 'CANONICAL' ? 'verified' : 'warning'}>
                        {row.unit_status === 'CANONICAL' ? 'Canonical' : 'Flagged'}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel className="lg:col-span-7 p-6 sm:p-7 space-y-4">
          <Eyebrow>Laboratory Unit Normalization</Eyebrow>
          <h3 className="font-serif text-xl text-ink-900">
            Observation counts by unit status
          </h3>
          <div className="h-[240px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={unitChart} layout="vertical" margin={{ left: 4, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E7EE" horizontal={false} />
                <XAxis
                  type="number"
                  tick={{ fontSize: 10.5, fill: '#64748B' }}
                  tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v))}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={126}
                  tick={{ fontSize: 9.5, fill: '#374151' }}
                />
                <Tooltip
                  formatter={(v: number) => formatNum(v)}
                  contentStyle={{ borderRadius: '4px', border: '1px solid #E2E7EE', fontSize: '12px' }}
                />
                <Bar dataKey="count" fill="#0D9488" radius={[0, 3, 3, 0]} barSize={22} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          {drugNorm && (
            <p className="text-xs text-ink-500 pt-2 border-t border-line">
              Medication normalization mapped{' '}
              <strong className="text-ink-900">{drugNorm.distinct_raw_descriptions}</strong> raw descriptions
              into <strong className="text-ink-900">{drugNorm.distinct_generic_names}</strong> canonical generic
              ingredients ({formatNum(drugNorm.metformin_rows_matched)} metformin rows matched).
            </p>
          )}
        </Panel>
      </div>

      {/* Rule Impact Ledger & Post-Death Summary */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 cv-auto">
        <Panel className="lg:col-span-8 p-6 space-y-4">
          <Eyebrow>Rule Impact Summary</Eyebrow>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left border-b border-line font-mono text-[11px] uppercase text-ink-500">
                  <th className="py-2 pr-4">Table</th>
                  <th className="py-2 pr-4">Rule</th>
                  <th className="py-2 pr-4">Category</th>
                  <th className="py-2 text-right">Affected Rows</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.rule_impact_summary.map((r, i) => (
                  <tr key={`${r.table_name}-${r.rule_id}-${i}`} className="hover:bg-slate-50/70">
                    <td className="py-2.5 pr-4 font-mono text-xs text-ink-700">{r.table_name}</td>
                    <td className="py-2.5 pr-4 font-mono text-xs font-medium text-ink-900">{r.rule_id}</td>
                    <td className="py-2.5 pr-4">
                      <Badge
                        tone={
                          r.category === 'REJECTED'
                            ? 'danger'
                            : r.category === 'FLAGGED'
                              ? 'warning'
                              : 'clinical'
                        }
                      >
                        {r.category}
                      </Badge>
                    </td>
                    <td className="py-2.5 text-right font-mono text-xs font-semibold text-ink-900 font-tabular">
                      {formatNum(r.affected_rows)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel className="lg:col-span-4 p-6 space-y-4">
          <Eyebrow>Post-Death Event Classification</Eyebrow>
          <p className="text-xs text-ink-500 leading-relaxed">
            Events dated after a patient’s recorded death date are retained and flagged rather than silently deleted, distinguishing UTC boundary offsets from expected mortality records.
          </p>
          <div className="space-y-3 pt-1">
            {Object.entries(postDeath).length === 0 ? (
              <p className="text-xs text-ink-500 italic">
                All post-death classifications are reflected in the Rule Impact table.
              </p>
            ) : (
              Object.entries(postDeath).map(([tbl, flags]) => (
                <div key={tbl} className="border border-line rounded-sm p-3 bg-slate-50">
                  <p className="font-mono text-xs font-semibold text-ink-900 mb-1.5 capitalize">
                    {tbl}
                  </p>
                  {Object.entries(flags).map(([flag, count]) => (
                    <div key={flag} className="flex justify-between text-xs py-0.5">
                      <span className="text-ink-500 font-mono truncate pr-2">{flag}</span>
                      <span className="font-mono font-medium text-ink-900">{formatNum(count)}</span>
                    </div>
                  ))}
                </div>
              ))
            )}
          </div>
        </Panel>
      </div>
    </div>
  );
});
