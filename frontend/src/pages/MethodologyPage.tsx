import { memo } from 'react';
import { CheckCircle2, FileCode2 } from 'lucide-react';
import type { MethodologyData } from '../api/types';
import { Badge, Eyebrow, Panel, SectionHeader } from '../components/ui';

export const MethodologyPage = memo(function MethodologyPage({ data }: { data: MethodologyData }) {
  return (
    <div className="space-y-8 animate-stage">
      <SectionHeader
        eyebrow="Methodology & Governance"
        title="How raw clinical records become verified research insights"
        description="Full technical traceability across ingestion, normalization, pseudonymization, dual-engine verification, and disclosure-protected API delivery."
        action={
          <Badge tone={data.reproducibility.dual_engine_match ? 'verified' : 'warning'}>
            <CheckCircle2 className="w-3.5 h-3.5" />
            Reproducible Run
          </Badge>
        }
      />

      {/* 5-Stage Engineering Timeline */}
      <Panel className="p-6 sm:p-8 space-y-6">
        <Eyebrow>End-to-End Processing Pipeline</Eyebrow>
        <ol className="divide-y divide-line">
          {data.pipeline_stages.map((stage) => (
            <li key={stage.step} className="py-5 first:pt-0 last:pb-0 flex gap-5">
              <div className="w-8 h-8 rounded-sm bg-obsidian-900 text-white font-mono text-xs font-semibold flex items-center justify-center shrink-0 mt-0.5">
                0{stage.step}
              </div>
              <div className="space-y-1.5">
                <h3 className="font-serif text-xl text-ink-900 font-medium">{stage.title}</h3>
                <p className="text-sm text-ink-500 leading-relaxed max-w-3xl">{stage.description}</p>
              </div>
            </li>
          ))}
        </ol>
      </Panel>

      {/* Definitions & Reproducibility */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <Panel className="lg:col-span-7 p-6 space-y-4">
          <div className="flex items-center gap-2">
            <FileCode2 className="w-4 h-4 text-clinical-600" />
            <Eyebrow>Clinical Definitions (RQ-01)</Eyebrow>
          </div>
          <div className="divide-y divide-line text-sm">
            {Object.entries(data.clinical_definitions).map(([k, v]) => (
              <div key={k} className="py-2.5 flex flex-col sm:flex-row sm:justify-between gap-1 sm:gap-4">
                <span className="font-mono text-xs text-ink-500">{k}</span>
                <span className="font-mono text-xs font-medium text-ink-900 sm:text-right">{String(v)}</span>
              </div>
            ))}
          </div>
        </Panel>

        <Panel className="lg:col-span-5 p-6 space-y-4">
          <Eyebrow>Reproducibility Metadata</Eyebrow>
          <div className="divide-y divide-line text-sm">
            <div className="py-2.5 flex justify-between">
              <span className="text-ink-500 text-xs">Pipeline Run ID</span>
              <span className="font-mono text-xs font-medium text-ink-900">
                {data.reproducibility.run_id ?? '—'}
              </span>
            </div>
            <div className="py-2.5 flex justify-between">
              <span className="text-ink-500 text-xs">Reference Cutoff Date</span>
              <span className="font-mono text-xs font-medium text-ink-900">
                {data.reproducibility.reference_date ?? '—'}
              </span>
            </div>
            <div className="py-2.5 flex justify-between">
              <span className="text-ink-500 text-xs">Date Shift Mode</span>
              <span className="font-mono text-xs font-medium text-ink-900">
                {data.reproducibility.date_shifted ? 'Enabled' : 'Disabled (literal dates)'}
              </span>
            </div>
            <div className="py-2.5 flex justify-between">
              <span className="text-ink-500 text-xs">DuckDB vs Pandas Match</span>
              <Badge tone={data.reproducibility.dual_engine_match ? 'verified' : 'warning'}>
                {data.reproducibility.dual_engine_match ? 'EXACT MATCH' : 'CHECK'}
              </Badge>
            </div>
          </div>
        </Panel>
      </div>

      {/* Limitations */}
      <Panel className="p-6 bg-slate-50/70 space-y-3">
        <Eyebrow>Known Limitations & Scope</Eyebrow>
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
