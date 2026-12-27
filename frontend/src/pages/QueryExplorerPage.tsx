import React, { memo, useMemo, useState } from 'react';
import { History, Lock, Play, ShieldAlert } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client';
import type {
  AggregateQueryRequest,
  AggregateQueryResponse,
  CatalogOptions,
} from '../api/types';
import { Badge, Eyebrow, Panel, SectionHeader } from '../components/ui';
import { formatNum } from '../utils';

interface HistoryEntry {
  timestamp: string;
  label: string;
  suppressed: boolean;
  count: number | null;
}

export const QueryExplorerPage = memo(function QueryExplorerPage({ catalog }: { catalog: CatalogOptions }) {
  const [diagnosisCode, setDiagnosisCode] = useState('44054006');
  const [drugName, setDrugName] = useState('metformin');
  const [labCode, setLabCode] = useState('');
  const [labOperator, setLabOperator] = useState<'>' | '>=' | '<' | '<=' | '='>('>');
  const [labValue, setLabValue] = useState('5.7');
  const [groupBy, setGroupBy] = useState<AggregateQueryRequest['group_by']>('age_band_at_cutoff');

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AggregateQueryResponse | null>(null);
  const [history, setHistory] = useState<HistoryEntry[]>([]);

  const selectedLab = catalog.labs.find((l) => l.code === labCode);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const payload: AggregateQueryRequest = {
        diagnosis_code: diagnosisCode || null,
        drug_generic_name: drugName || null,
        lab_code: labCode || null,
        lab_operator: labCode ? labOperator : null,
        lab_value: labCode ? Number(labValue) : null,
        lab_unit: labCode ? selectedLab?.unit ?? null : null,
        group_by: groupBy,
      };
      const res = await api.runAggregateQuery(payload);
      setResult(res);
      const parts = [
        diagnosisCode ? `dx:${diagnosisCode}` : null,
        drugName ? `drug:${drugName}` : null,
        labCode ? `lab:${labCode}${labOperator}${labValue}` : null,
      ].filter(Boolean);
      setHistory((prev) => [
        {
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          label: `${parts.join(' + ')} (${groupBy})`,
          suppressed: res.suppressed,
          count: res.count,
        },
        ...prev.slice(0, 7),
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Query failed.');
    } finally {
      setLoading(false);
    }
  };

  const chartData = useMemo(
    () =>
      result?.groups
        ?.filter((g) => !g.suppressed && g.count !== null)
        .map((g) => ({ group: g.group, count: g.count ?? 0 })) ?? [],
    [result]
  );

  return (
    <div className="space-y-8 animate-stage">
      <SectionHeader
        eyebrow="Aggregate Query Explorer"
        title="Disclosure-protected cohort queries"
        description="Build parameterized aggregate queries using approved catalog options only (codes with ≥ 10 patients). No arbitrary SQL and no individual patient rows."
        action={
          <Badge tone="clinical">
            <Lock className="w-3 h-3" />
            k ≥ {catalog.k_threshold} Enforced
          </Badge>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Query Builder Form */}
        <Panel className="lg:col-span-5 p-6 space-y-5">
          <Eyebrow>Approved Query Filters</Eyebrow>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label htmlFor="dx-select" className="block text-xs font-medium text-ink-700">
                Diagnosis (SNOMED CT · ≥ {catalog.k_threshold} patients)
              </label>
              <select
                id="dx-select"
                value={diagnosisCode}
                onChange={(e) => setDiagnosisCode(e.target.value)}
                className="w-full h-10 px-3 text-sm bg-white border border-line rounded-sm focus:outline-none focus:ring-2 focus:ring-clinical-500"
              >
                <option value="">Any diagnosis</option>
                {catalog.diagnoses.map((d) => (
                  <option key={d.code} value={d.code}>
                    {d.label} ({d.code})
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="drug-select" className="block text-xs font-medium text-ink-700">
                Medication (Generic ingredient)
              </label>
              <select
                id="drug-select"
                value={drugName}
                onChange={(e) => setDrugName(e.target.value)}
                className="w-full h-10 px-3 text-sm bg-white border border-line rounded-sm focus:outline-none focus:ring-2 focus:ring-clinical-500"
              >
                <option value="">Any medication</option>
                {catalog.drugs.map((d) => (
                  <option key={d.value} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="lab-select" className="block text-xs font-medium text-ink-700">
                Laboratory Filter (optional)
              </label>
              <select
                id="lab-select"
                value={labCode}
                onChange={(e) => setLabCode(e.target.value)}
                className="w-full h-10 px-3 text-sm bg-white border border-line rounded-sm focus:outline-none focus:ring-2 focus:ring-clinical-500"
              >
                <option value="">No lab filter</option>
                {catalog.labs.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.label} ({l.unit})
                  </option>
                ))}
              </select>
            </div>

            {labCode && (
              <div className="grid grid-cols-3 gap-2">
                <select
                  aria-label="Laboratory comparison operator"
                  value={labOperator}
                  onChange={(e) => setLabOperator(e.target.value as '>' | '>=' | '<' | '<=' | '=')}
                  className="h-10 px-2 text-sm font-mono bg-white border border-line rounded-sm"
                >
                  <option value=">">&gt;</option>
                  <option value=">=">&gt;=</option>
                  <option value="<">&lt;</option>
                  <option value="<=">&lt;=</option>
                  <option value="=">=</option>
                </select>
                <input
                  aria-label="Laboratory threshold value"
                  type="number"
                  step="any"
                  value={labValue}
                  onChange={(e) => setLabValue(e.target.value)}
                  className="col-span-2 h-10 px-3 text-sm font-mono bg-white border border-line rounded-sm"
                />
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="group-select" className="block text-xs font-medium text-ink-700">
                Group By (at most 1 dimension)
              </label>
              <select
                id="group-select"
                value={groupBy}
                onChange={(e) => setGroupBy(e.target.value as AggregateQueryRequest['group_by'])}
                className="w-full h-10 px-3 text-sm bg-white border border-line rounded-sm focus:outline-none focus:ring-2 focus:ring-clinical-500"
              >
                <option value="age_band_at_cutoff">Age Band (at cutoff)</option>
                <option value="gender">Gender</option>
                <option value="race_group">Race Group</option>
                <option value="ethnicity">Ethnicity</option>
                <option value="none">Total only (no grouping)</option>
              </select>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full inline-flex items-center justify-center gap-2 h-10 bg-obsidian-900 hover:bg-obsidian-800 disabled:opacity-60 text-white text-sm font-medium rounded-sm transition-colors"
            >
              <Play className="w-3.5 h-3.5 text-clinical-500" />
              {loading ? 'Running protected query…' : 'Run Aggregate Query'}
            </button>
          </form>

          {error && (
            <div className="p-3 bg-rose-50 border border-rose-200 rounded-sm text-xs text-rose-800">
              {error}
            </div>
          )}
        </Panel>

        {/* Results Panel */}
        <div className="lg:col-span-7 space-y-6">
          <Panel className="p-6 sm:p-7 min-h-[340px] flex flex-col justify-center">
            {!result ? (
              <div className="text-center space-y-2 py-12">
                <Lock className="w-8 h-8 text-slate-300 mx-auto" />
                <p className="font-serif text-xl text-ink-900">Ready to run a protected aggregate</p>
                <p className="text-sm text-ink-500 max-w-sm mx-auto">
                  Select approved clinical filters on the left. Results under 10 patients and differencing queries are uniformly suppressed.
                </p>
              </div>
            ) : result.suppressed ? (
              <div className="p-6 bg-amber-50 border border-amber-200 rounded-sm space-y-3">
                <div className="flex items-center gap-2 text-amber-800">
                  <ShieldAlert className="w-5 h-5" />
                  <Eyebrow className="text-amber-800">Disclosure Protection Active</Eyebrow>
                </div>
                <p className="font-serif text-2xl text-amber-950">Result Suppressed</p>
                <p className="text-sm text-amber-900/90 leading-relaxed">
                  {result.message ??
                    'This aggregate cannot be displayed because it falls below the minimum cell threshold or poses a differencing risk.'}
                </p>
                <p className="font-mono text-[11px] text-amber-800">
                  Policy code: {result.reason ?? 'SUPPRESSED'} · Zero indirect count disclosed.
                </p>
              </div>
            ) : (
              <div className="space-y-5">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <Eyebrow>Aggregate Cohort Result</Eyebrow>
                    <p className="font-serif text-4xl font-medium text-ink-900 font-tabular mt-1">
                      {formatNum(result.count)} <span className="text-lg text-ink-500 font-sans font-normal">patients</span>
                    </p>
                  </div>
                  {result.complementary_suppression_applied && (
                    <Badge tone="warning">Complementary suppression active</Badge>
                  )}
                </div>

                {result.groups && result.groups.length > 0 && (
                  <>
                    <div className="h-[220px] w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#E2E7EE" vertical={false} />
                          <XAxis dataKey="group" tick={{ fontSize: 11.5, fill: '#374151' }} />
                          <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                          <Tooltip
                            formatter={(v: number) => `${formatNum(v)} patients`}
                            contentStyle={{ borderRadius: '4px', border: '1px solid #E2E7EE', fontSize: '12px' }}
                          />
                          <Bar dataKey="count" fill="#0D9488" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                    <div className="flex flex-wrap gap-2 pt-2 border-t border-line">
                      {result.groups
                        .filter((g) => g.suppressed)
                        .map((g) => (
                          <Badge key={g.group} tone="warning">
                            {g.group}: Suppressed ({g.suppression_type?.toLowerCase()})
                          </Badge>
                        ))}
                    </div>
                  </>
                )}
              </div>
            )}
          </Panel>

          {/* Session History */}
          {history.length > 0 && (
            <Panel className="p-5 space-y-3">
              <div className="flex items-center gap-2">
                <History className="w-4 h-4 text-ink-500" />
                <Eyebrow>Disclosure-Safe Session History</Eyebrow>
              </div>
              <div className="divide-y divide-line text-xs">
                {history.map((h, i) => (
                  <div key={`${h.timestamp}-${i}`} className="py-2 flex items-center justify-between gap-3">
                    <span className="font-mono text-ink-700 truncate">{h.label}</span>
                    <div className="flex items-center gap-2 shrink-0">
                      <Badge tone={h.suppressed ? 'warning' : 'verified'}>
                        {h.suppressed ? 'Suppressed' : formatNum(h.count)}
                      </Badge>
                      <span className="text-ink-400 font-mono">{h.timestamp}</span>
                    </div>
                  </div>
                ))}
              </div>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
});
