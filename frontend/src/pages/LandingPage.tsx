import { memo } from 'react';
import { ArrowDown, ArrowRight, CheckCircle2, FileCheck2, Lock, ShieldCheck } from 'lucide-react';
import type { OverviewData, PrivacyReportData, RQ01Data } from '../api/types';
import { HeroStreamViz } from '../components/landing/HeroStreamViz';
import { useAnimatedNumber, useInView } from '../components/landing/hooks';
import { InteractivePipeline } from '../components/landing/InteractivePipeline';
import { InteractiveRQ01Funnel } from '../components/landing/InteractiveRQ01Funnel';
import { LandingNav, MeridianLogo } from '../components/landing/LandingNav';
import { PrivacyArchitecture } from '../components/landing/PrivacyArchitecture';
import { WorkspacePreview } from '../components/landing/WorkspacePreview';
import type { NavTab } from '../components/Layout';
import { cn, formatNum } from '../utils';

const MetricCell = memo(function MetricCell({
  target,
  label,
  sub,
  accent,
  active,
}: {
  target: number;
  label: string;
  sub: string;
  accent?: boolean;
  active: boolean;
}) {
  const display = useAnimatedNumber(target, active);
  return (
    <div className="p-6 sm:p-7 space-y-1.5">
      <p
        className={cn(
          'font-serif text-[38px] sm:text-[46px] leading-none font-medium font-tabular tracking-[-0.03em]',
          accent ? 'text-finding-600' : 'text-ink-900'
        )}
      >
        {formatNum(display)}
      </p>
      <p className="text-sm font-semibold text-ink-900">{label}</p>
      <p className="font-mono text-[10.5px] text-ink-500 leading-relaxed">{sub}</p>
    </div>
  );
});

export function LandingPage({
  overview,
  rq01,
  privacy,
  apiError,
  onNavigateWorkspace,
}: {
  overview: OverviewData | null;
  rq01: RQ01Data | null;
  privacy: PrivacyReportData | null;
  apiError: string | null;
  onNavigateWorkspace: (tab: NavTab) => void;
}) {
  const metricsView = useInView(0.15);
  const pipelineView = useInView(0.08);
  const researchView = useInView(0.08);
  const privacyView = useInView(0.08);
  const previewView = useInView(0.08);

  const sourceRows = overview?.source_records_processed ?? 0;
  const patients = overview?.curated_counts.patients ?? 0;
  const observations = overview?.curated_counts.observations ?? 0;
  const rqCount = rq01?.final_eligible_patients ?? 0;

  return (
    <div className="min-h-screen pearl-canvas text-ink-900 overflow-x-clip">
      <LandingNav onEnterWorkspace={() => onNavigateWorkspace('overview')} />

      {/* SECTION B: LUMINOUS EDITORIAL HERO */}
      <section className="relative pt-32 pb-16 sm:pt-40 sm:pb-20">
        <div className="max-w-[1220px] mx-auto px-5 sm:px-8 grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-10 items-center">
          <div className="lg:col-span-6 space-y-6">
            <div className="inline-flex items-center gap-2 font-mono text-[10.5px] uppercase tracking-[0.14em] text-clinical-700 glass-subtle px-3 py-1 rounded-full">
              <span className="w-1.5 h-1.5 rounded-full bg-clinical-600" />
              Privacy-First Clinical Research
            </div>

            <h1
              className="font-serif font-medium tracking-[-0.03em] leading-[1.06] text-obsidian-900"
              style={{ fontSize: 'clamp(2.15rem, 5.2vw, 4.35rem)' }}
            >
              Clinical intelligence.
              <span className="block italic text-clinical-700 font-normal mt-1">
                Without compromising privacy.
              </span>
            </h1>

            <p className="text-[15.5px] sm:text-[17px] text-ink-500 leading-[1.6] max-w-[52ch]">
              From raw electronic health records to reproducible research insights. Meridian transforms fragmented clinical data into normalized, privacy-protected datasets researchers can query with confidence.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-2">
              <button
                onClick={() => onNavigateWorkspace('overview')}
                className="inline-flex items-center gap-2 px-6 py-3 bg-obsidian-900 hover:bg-obsidian-800 active:scale-[0.98] text-white text-sm font-medium rounded-xl transition-all shadow-[0_12px_28px_-12px_rgba(13,21,32,0.5)]"
              >
                Explore the Platform
                <ArrowRight className="w-4 h-4 text-clinical-500" />
              </button>
              <button
                onClick={() =>
                  document.getElementById('platform')?.scrollIntoView({ behavior: 'smooth' })
                }
                className="inline-flex items-center gap-2 px-5 py-3 glass-panel hover:bg-white active:scale-[0.98] text-ink-900 text-sm font-medium rounded-xl transition-all"
              >
                How It Works
                <ArrowDown className="w-4 h-4 text-ink-500" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-4 pt-3 text-[11px] font-mono text-ink-500">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-clinical-600" />
                Verified research pipeline
              </span>
              <span className="text-slate-300">·</span>
              <span className="inline-flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5 text-clinical-600" />
                Aggregate-only access (k ≥ 10)
              </span>
            </div>
          </div>

          <div className="lg:col-span-6">
            <HeroStreamViz
              rq01Count={rq01?.final_eligible_patients ?? null}
              checksPassed={privacy?.leak_scan.total_checks ?? null}
            />
          </div>
        </div>
      </section>

      {apiError && (
        <div className="max-w-[1220px] mx-auto px-5 sm:px-8 pb-4">
          <div className="bg-amber-50/90 border border-amber-200 rounded-xl px-4 py-2.5 text-center text-xs text-amber-900 font-mono">
            Live API unreachable ({apiError}). Start FastAPI on port 8000 to view verified live metrics.
          </div>
        </div>
      )}

      {/* SECTION C: FLOATING GLASS METRICS STRIP */}
      <section className="max-w-[1220px] mx-auto px-5 sm:px-8 py-4">
        <div
          ref={metricsView.ref}
          className="glass-panel rounded-2xl grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 sm:divide-x divide-slate-200/70"
        >
          <MetricCell
            target={sourceRows}
            label="Source records processed"
            sub="4 read-only synthetic CSV extracts"
            active={metricsView.inView && sourceRows > 0}
          />
          <MetricCell
            target={patients}
            label="De-identified patients"
            sub="Synthetic cohort · HMAC-SHA256"
            active={metricsView.inView && patients > 0}
          />
          <MetricCell
            target={observations}
            label="Normalized observations"
            sub="Units standardized · Exact dedup"
            active={metricsView.inView && observations > 0}
          />
          <MetricCell
            target={rqCount}
            label="RQ-01 eligible patients"
            sub="Dual-engine verified (DuckDB = Pandas)"
            accent
            active={metricsView.inView && rqCount > 0}
          />
        </div>
      </section>

      {/* SECTION D: INTERACTIVE 5-STAGE PIPELINE */}
      <section id="platform" className="cv-auto max-w-[1220px] mx-auto px-5 sm:px-8 py-20 sm:py-24">
        <div
          ref={pipelineView.ref}
          className={cn('space-y-10 reveal-base', pipelineView.inView && 'reveal-visible')}
        >
          <div className="max-w-2xl space-y-3">
            <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-clinical-700 font-semibold">
              The Meridian Pipeline
            </p>
            <h2
              className="font-serif leading-[1.08] font-medium text-ink-900 tracking-[-0.025em]"
              style={{ fontSize: 'clamp(2rem, 3.6vw, 3rem)' }}
            >
              From fragmented records to trusted research.
            </h2>
            <p className="text-[15px] text-ink-500 leading-relaxed">
              Every stage enforces auditable rules, reconciles row counts, and prevents silent data loss before researchers touch an aggregate.
            </p>
          </div>
          <InteractivePipeline />
        </div>
      </section>

      {/* SECTION E: RESEARCH FINDING RQ-01 */}
      <section id="research" className="cv-auto glass-section border-y border-white/80 py-20 sm:py-24">
        <div
          ref={researchView.ref}
          className={cn(
            'max-w-[1220px] mx-auto px-5 sm:px-8 space-y-10 reveal-base',
            researchView.inView && 'reveal-visible'
          )}
        >
          <div className="max-w-2xl space-y-3">
            <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-finding-600 font-semibold">
              Primary Clinical Investigation · RQ-01
            </p>
            <h2
              className="font-serif leading-[1.08] font-medium text-ink-900 tracking-[-0.025em]"
              style={{ fontSize: 'clamp(2rem, 3.6vw, 3rem)' }}
            >
              A research question.{' '}
              <span className="italic text-ink-500 font-normal">An independently verified answer.</span>
            </h2>
          </div>

          {rq01 ? (
            <InteractiveRQ01Funnel
              rq01={rq01}
              onOpenExplorer={() => onNavigateWorkspace('rq01')}
            />
          ) : (
            <div className="glass-panel rounded-xl p-10 text-center text-sm text-ink-500">
              Live RQ-01 funnel unavailable while backend API is offline.
            </div>
          )}
        </div>
      </section>

      {/* SECTION F: PRIVACY BY DESIGN */}
      <section id="privacy" className="cv-auto max-w-[1220px] mx-auto px-5 sm:px-8 py-20 sm:py-24">
        <div
          ref={privacyView.ref}
          className={cn('space-y-10 reveal-base', privacyView.inView && 'reveal-visible')}
        >
          <div className="max-w-2xl space-y-3">
            <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-clinical-700 font-semibold">
              Privacy Engineering
            </p>
            <h2
              className="font-serif leading-[1.08] font-medium text-ink-900 tracking-[-0.025em]"
              style={{ fontSize: 'clamp(2rem, 3.6vw, 3rem)' }}
            >
              Privacy isn’t an afterthought.{' '}
              <span className="italic text-clinical-700 font-normal">It’s the architecture.</span>
            </h2>
          </div>
          <PrivacyArchitecture privacy={privacy} />
        </div>
      </section>

      {/* SECTION G: WORKSPACE PREVIEW */}
      <section id="workspace" className="cv-auto max-w-[1220px] mx-auto px-5 sm:px-8 pb-20 sm:pb-24">
        <div
          ref={previewView.ref}
          className={cn('space-y-10 reveal-base', previewView.inView && 'reveal-visible')}
        >
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
            <div className="max-w-2xl space-y-3">
              <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-clinical-700 font-semibold">
                Live Workspace Preview
              </p>
              <h2
                className="font-serif leading-[1.08] font-medium text-ink-900 tracking-[-0.025em]"
                style={{ fontSize: 'clamp(1.9rem, 3.2vw, 2.75rem)' }}
              >
                Six focused views built for clarity and rigor.
              </h2>
            </div>
            <button
              onClick={() => onNavigateWorkspace('overview')}
              className="inline-flex items-center gap-2 text-sm font-medium text-clinical-700 hover:text-clinical-600 shrink-0"
            >
              Launch full workspace
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
          <WorkspacePreview onSelectTab={onNavigateWorkspace} />
        </div>
      </section>

      {/* SECTION H & I: METHODOLOGY & CREDIBILITY */}
      <section id="methodology" className="cv-auto glass-section border-t border-white/80 py-20 sm:py-24">
        <div className="max-w-[1220px] mx-auto px-5 sm:px-8 grid grid-cols-1 lg:grid-cols-12 gap-10 items-start">
          <div className="lg:col-span-5 space-y-4">
            <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-ink-500 font-semibold">
              Research Credibility
            </p>
            <h2
              className="font-serif leading-[1.1] font-medium text-ink-900 tracking-[-0.025em]"
              style={{ fontSize: 'clamp(1.9rem, 3vw, 2.5rem)' }}
            >
              Research you can inspect. Results you can reproduce.
            </h2>
            <p className="text-sm text-ink-500 leading-relaxed">
              Every clinical code, normalization rule, rejection reason, and disclosure boundary is documented openly. All figures come from the synthetic Coherent Data Set (MITRE, CC BY 4.0) — descriptive observational counts, not causal claims.
            </p>
            <div className="flex flex-wrap gap-2.5 pt-2">
              {[
                ['methodology', 'Methodology'],
                ['quality', 'Data Quality'],
                ['privacy', 'Privacy Center'],
              ].map(([tab, label]) => (
                <button
                  key={tab}
                  onClick={() => onNavigateWorkspace(tab as NavTab)}
                  className="glass-panel hover:bg-white px-4 py-2 text-xs font-medium rounded-lg transition-colors"
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-4">
            {[
              { icon: FileCheck2, title: 'Dual-Engine Verification', desc: 'DuckDB SQL and independent Pandas confirm exact equality on every cohort stage.' },
              { icon: ShieldCheck, title: 'Privacy-First Storage', desc: 'Physical separation between clinical_research.duckdb and private_audit.duckdb.' },
              { icon: CheckCircle2, title: 'Honest Uncertainty', desc: 'Globulin 10834-0 g/L rows are flagged transparently rather than silently rescaled.' },
              { icon: Lock, title: 'Aggregate-Only API', desc: 'Parameterized queries with k ≥ 10, complementary & differencing protection.' },
              { icon: FileCheck2, title: 'Auditable Ingestion', desc: '1,891,032 source rows reconciled with zero silent drops.' },
              { icon: CheckCircle2, title: 'Single-Command Run', desc: 'Reproduce the entire pipeline end-to-end with python -m src.cli run.' },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div key={item.title} className="glass-panel rounded-xl p-5 space-y-2">
                  <Icon className="w-4 h-4 text-clinical-600" />
                  <h4 className="font-serif text-[19px] tracking-[-0.015em] text-ink-900 font-medium">
                    {item.title}
                  </h4>
                  <p className="text-xs text-ink-500 leading-relaxed">{item.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* SECTION J: FINAL CTA */}
      <section className="max-w-[1220px] mx-auto px-5 sm:px-8 pb-20">
        <div className="bg-obsidian-900 text-white rounded-2xl p-10 sm:p-16 text-center relative overflow-hidden shadow-[0_30px_60px_-24px_rgba(13,21,32,0.5)]">
          <div className="absolute inset-0 dark-grid opacity-55 pointer-events-none" />
          <div className="relative z-10 max-w-2xl mx-auto space-y-6">
            <h2
              className="font-serif leading-[1.08] font-medium tracking-[-0.025em]"
              style={{ fontSize: 'clamp(2rem, 3.8vw, 3.2rem)' }}
            >
              Better research begins with better foundations.
            </h2>
            <p className="text-sm sm:text-base text-slate-300 leading-relaxed">
              Explore how Meridian turns fragmented clinical records into privacy-protected research insights.
            </p>
            <div className="flex flex-wrap items-center justify-center gap-3.5 pt-2">
              <button
                onClick={() => onNavigateWorkspace('overview')}
                className="inline-flex items-center gap-2 px-6 py-3 bg-clinical-600 hover:bg-clinical-500 active:scale-[0.98] text-white text-sm font-medium rounded-xl transition-all"
              >
                Enter Meridian Workspace
                <ArrowRight className="w-4 h-4" />
              </button>
              <button
                onClick={() => onNavigateWorkspace('methodology')}
                className="inline-flex items-center gap-2 px-6 py-3 bg-white/10 hover:bg-white/15 active:scale-[0.98] text-white border border-white/15 text-sm font-medium rounded-xl transition-all"
              >
                Explore the Methodology
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* SECTION K: FOOTER */}
      <footer className="border-t border-slate-200/70 bg-white/60 py-10">
        <div className="max-w-[1220px] mx-auto px-5 sm:px-8 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-6">
          <MeridianLogo />
          <div className="flex flex-wrap gap-6 text-xs text-ink-500">
            <button onClick={() => onNavigateWorkspace('overview')} className="hover:text-ink-900">
              Workspace
            </button>
            <button onClick={() => onNavigateWorkspace('rq01')} className="hover:text-ink-900">
              Research
            </button>
            <button onClick={() => onNavigateWorkspace('privacy')} className="hover:text-ink-900">
              Privacy
            </button>
            <button onClick={() => onNavigateWorkspace('methodology')} className="hover:text-ink-900">
              Methodology
            </button>
          </div>
          <p className="font-mono text-[10.5px] text-ink-400">
            Dumroo.ai Hackathon · Synthetic Coherent Data Set (CC BY 4.0)
          </p>
        </div>
      </footer>
    </div>
  );
}
