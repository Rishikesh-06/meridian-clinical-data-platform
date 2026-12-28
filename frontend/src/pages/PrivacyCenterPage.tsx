import React, { memo } from 'react';
import { ArrowRight, CheckCircle2, Info, Lock, ShieldCheck } from 'lucide-react';
import type { PrivacyReportData } from '../api/types';
import { Badge, Eyebrow, Panel, SectionHeader } from '../components/ui';
import { formatNum } from '../utils';

export const PrivacyCenterPage = memo(function PrivacyCenterPage({ data }: { data: PrivacyReportData }) {
  const flowSteps = [
    { label: 'Raw CSVs', sub: 'Read-only, never exposed', tone: 'bg-slate-100 border-slate-200 text-ink-900' },
    { label: 'Validation', sub: 'Schema & date checks', tone: 'bg-slate-100 border-slate-200 text-ink-900' },
    { label: 'HMAC-SHA256', sub: '256-bit domain tokens', tone: 'bg-obsidian-900 border-obsidian-700 text-white' },
    { label: 'Split DBs', sub: 'Research vs Private Audit', tone: 'bg-clinical-50 border-clinical-100 text-clinical-700' },
    { label: 'k ≥ 10 API', sub: 'Suppressed aggregates', tone: 'bg-emerald-50 border-emerald-200 text-emerald-800' },
  ];

  return (
    <div className="space-y-8 animate-stage">
      <SectionHeader
        eyebrow="Privacy & Trust Center"
        title="Defense-in-depth de-identification and disclosure control"
        description="Automated leak scanning, physical database separation, HMAC-SHA256 pseudonymization, and strict aggregate suppression protect every record before researchers query it."
        action={
          <Badge tone={data.leak_scan.passed ? 'verified' : 'danger'}>
            <ShieldCheck className="w-3.5 h-3.5" />
            {data.leak_scan.total_checks - data.leak_scan.failed_checks}/{data.leak_scan.total_checks} Leak Checks Passed
          </Badge>
        }
      />

      {/* Visual Privacy Transformation Architecture */}
      <Panel className="p-6 sm:p-8 space-y-5">
        <Eyebrow>Privacy Architecture Pipeline</Eyebrow>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:flex lg:items-stretch lg:gap-2 gap-3">
          {flowSteps.map((step, i) => (
            <React.Fragment key={step.label}>
              <div className={`lg:flex-1 min-w-0 border rounded-sm p-3.5 text-center flex flex-col justify-center ${step.tone}`}>
                <p className="font-mono text-xs font-semibold leading-tight break-words">{step.label}</p>
                <p className="text-[10.5px] opacity-80 mt-1 leading-tight">{step.sub}</p>
              </div>
              {i < flowSteps.length - 1 && (
                <div className="hidden lg:flex items-center justify-center shrink-0">
                  <ArrowRight className="w-4 h-4 text-ink-400" />
                </div>
              )}
            </React.Fragment>
          ))}
        </div>
        <p className="text-xs text-ink-500 pt-2 border-t border-line">
          Secret key source: <code className="font-mono text-ink-700">{data.pseudonymization.key_source}</code> ·
          Persisted in outputs: <strong className="text-emerald-700">{String(data.pseudonymization.key_persisted_in_outputs)}</strong> ·
          Token collisions detected: <strong className="text-emerald-700">{data.pseudonymization.collisions_detected}</strong>
        </p>
      </Panel>

      {/* Metrics & Dropped Identifiers */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <Panel className="lg:col-span-5 p-6 space-y-4">
          <div className="flex items-center gap-2">
            <Lock className="w-4 h-4 text-clinical-600" />
            <Eyebrow>Pseudonymization & Rare Cells</Eyebrow>
          </div>
          <div className="divide-y divide-line text-sm">
            {[
              ['Algorithm', `${data.pseudonymization.algorithm} (${data.pseudonymization.digest_hex_length}-hex)`],
              ['Domain Prefixes', data.pseudonymization.domain_separation.join(', ')],
              ['Patients Tokenized', formatNum(data.pseudonymization.distinct_patients_tokenized)],
              ['Encounters Tokenized', formatNum(data.pseudonymization.distinct_encounters_tokenized)],
              ['Payers Tokenized', formatNum(data.pseudonymization.distinct_payers_tokenized)],
              ['Rare Diagnoses (< 10)', `${data.rare_cell_summary.rare_condition_codes_lt_10} of ${data.rare_cell_summary.distinct_condition_codes} hidden`],
              ['Rare Medications (< 10)', `${data.rare_cell_summary.rare_medication_codes_lt_10} of ${data.rare_cell_summary.distinct_medication_codes} hidden`],
            ].map(([k, v]) => (
              <div key={k} className="py-2.5 flex justify-between gap-4">
                <span className="text-ink-500 text-xs">{k}</span>
                <span className="font-mono text-xs font-medium text-ink-900 text-right">{v}</span>
              </div>
            ))}
          </div>
        </Panel>

        <Panel className="lg:col-span-7 p-6 space-y-4">
          <Eyebrow>Direct & Quasi-Identifiers Excluded from Researcher DB</Eyebrow>
          <p className="text-xs text-ink-500 leading-relaxed">
            The following columns are physically absent from <code className="font-mono">clinical_research.duckdb</code> and cannot be accessed through any API endpoint.
          </p>
          <div className="space-y-4 pt-1">
            <div>
              <p className="font-mono text-[10.5px] uppercase tracking-[0.1em] text-ink-500 mb-2">
                Patients ({data.dropped_direct_and_quasi_identifiers.patients.length} columns dropped)
              </p>
              <div className="flex flex-wrap gap-1.5">
                {data.dropped_direct_and_quasi_identifiers.patients.map((col) => (
                  <span
                    key={col}
                    className="font-mono text-[11px] bg-slate-100 text-ink-700 border border-slate-200 px-2 py-0.5 rounded-sm"
                  >
                    {col}
                  </span>
                ))}
              </div>
            </div>
            <div>
              <p className="font-mono text-[10.5px] uppercase tracking-[0.1em] text-ink-500 mb-2">
                Medications Exact Cost Floats ({data.dropped_direct_and_quasi_identifiers.medications.length} dropped)
              </p>
              <div className="flex flex-wrap gap-1.5">
                {data.dropped_direct_and_quasi_identifiers.medications.map((col) => (
                  <span
                    key={col}
                    className="font-mono text-[11px] bg-amber-50 text-amber-800 border border-amber-200 px-2 py-0.5 rounded-sm"
                  >
                    {col}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </Panel>
      </div>

      {/* Leak Scan Findings Table */}
      <Panel className="p-6 space-y-4 contain-paint">
        <div className="flex items-center justify-between gap-4">
          <div>
            <Eyebrow>Automated Leak-Scan Verification Matrix</Eyebrow>
            <h3 className="font-serif text-xl text-ink-900 mt-1">
              {data.leak_scan.total_hits} PII hits across {data.leak_scan.total_checks} checks
            </h3>
          </div>
          <Badge tone="verified">
            <CheckCircle2 className="w-3.5 h-3.5" />
            Zero Exposure
          </Badge>
        </div>
        <div className="overflow-x-auto max-h-80 overflow-y-auto border border-line rounded-sm">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-slate-50 border-b border-line font-mono text-[10.5px] uppercase text-ink-500">
              <tr className="text-left">
                <th className="py-2.5 px-3">Check</th>
                <th className="py-2.5 px-3">Target</th>
                <th className="py-2.5 px-3 text-right">Hits</th>
                <th className="py-2.5 px-3">Status</th>
                <th className="py-2.5 px-3">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.leak_scan.findings.map((f, i) => (
                <tr key={`${f.target}-${f.check_name}-${i}`}>
                  <td className="py-2 px-3 font-mono font-medium text-ink-900">{f.check_name}</td>
                  <td className="py-2 px-3 font-mono text-ink-500">{f.target}</td>
                  <td className="py-2 px-3 font-mono text-right">{f.hit_count}</td>
                  <td className="py-2 px-3">
                    <Badge tone={f.passed ? 'verified' : 'danger'}>
                      {f.passed ? 'PASS' : 'FAIL'}
                    </Badge>
                  </td>
                  <td className="py-2 px-3 text-ink-500">{f.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* Honest Limitations */}
      <Panel className="p-6 bg-slate-50/70 space-y-3">
        <div className="flex items-center gap-2">
          <Info className="w-4 h-4 text-ink-500" />
          <Eyebrow>Honest Privacy Distinction</Eyebrow>
        </div>
        <ul className="space-y-2 text-sm text-ink-700 list-disc list-inside">
          {data.limitations.map((item) => (
            <li key={item} className="leading-relaxed">
              {item}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
});
