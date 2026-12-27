import { memo } from 'react';
import {
  Activity,
  ArrowUpRight,
  BookOpen,
  Database,
  Filter,
  LayoutDashboard,
  ShieldCheck,
} from 'lucide-react';
import type { NavTab } from '../Layout';

const MODULES: Array<{
  id: NavTab;
  title: string;
  route: string;
  desc: string;
  icon: React.ComponentType<{ className?: string }>;
  accent: string;
}> = [
  {
    id: 'overview',
    title: 'Overview',
    route: '/workspace',
    desc: 'Executive research briefing, reconciliation chart, and headline 66-patient finding.',
    icon: LayoutDashboard,
    accent: 'text-clinical-600',
  },
  {
    id: 'rq01',
    title: 'RQ-01 Explorer',
    route: '/workspace/rq01',
    desc: 'Interactive 6-stage cohort funnel, rule inspector, and boundary sensitivity chart.',
    icon: Filter,
    accent: 'text-finding-600',
  },
  {
    id: 'quality',
    title: 'Data Quality',
    route: '/workspace/quality',
    desc: 'Globulin 10834-0 warning, unit normalization stats, and full rule-impact ledger.',
    icon: Activity,
    accent: 'text-clinical-600',
  },
  {
    id: 'privacy',
    title: 'Privacy Center',
    route: '/workspace/privacy',
    desc: '26/26 leak-scan matrix, dropped identifier inventory, and rare-cell posture.',
    icon: ShieldCheck,
    accent: 'text-emerald-700',
  },
  {
    id: 'explorer',
    title: 'Query Explorer',
    route: '/workspace/query',
    desc: 'Approved-catalog query builder with k ≥ 10 suppression and grouped charts.',
    icon: Database,
    accent: 'text-clinical-600',
  },
  {
    id: 'methodology',
    title: 'Methodology',
    route: '/workspace/methodology',
    desc: '5-stage engineering timeline, clinical definitions, and reproducibility metadata.',
    icon: BookOpen,
    accent: 'text-ink-700',
  },
];

export const WorkspacePreview = memo(function WorkspacePreview({
  onSelectTab,
}: {
  onSelectTab: (tab: NavTab) => void;
}) {
  return (
    <div className="glass-panel rounded-2xl overflow-hidden contain-paint">
      {/* Sleek Light Frosted Browser Chrome */}
      <div className="flex items-center justify-between px-4 sm:px-5 py-3 bg-white/75 border-b border-slate-200/70">
        <div className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-slate-300" />
          <span className="w-2.5 h-2.5 rounded-full bg-slate-300" />
          <span className="w-2.5 h-2.5 rounded-full bg-slate-300" />
        </div>
        <div className="font-mono text-[11px] text-ink-500 bg-slate-50/90 border border-slate-200/80 px-3.5 py-0.5 rounded-md">
          meridian.local / workspace
        </div>
        <span className="font-mono text-[10px] text-clinical-700 font-semibold hidden sm:inline">
          6 LIVE MODULES
        </span>
      </div>

      <div className="p-5 sm:p-8 pearl-canvas">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {MODULES.map((mod) => {
            const Icon = mod.icon;
            return (
              <button
                key={mod.id}
                onClick={() => onSelectTab(mod.id)}
                className="group text-left bg-white/80 hover:bg-white border border-white/90 hover:border-clinical-600/60 rounded-xl p-5 shadow-[0_6px_20px_-14px_rgba(15,23,42,0.12)] transition-all duration-200 active:scale-[0.985] flex flex-col justify-between gap-4 focus:outline-none focus:ring-2 focus:ring-clinical-500"
              >
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <Icon className={`w-5 h-5 ${mod.accent}`} />
                    <ArrowUpRight className="w-4 h-4 text-ink-400 group-hover:text-clinical-600 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform" />
                  </div>
                  <h4 className="font-serif text-[21px] tracking-[-0.015em] text-ink-900 font-medium">
                    {mod.title}
                  </h4>
                  <p className="text-xs text-ink-500 leading-relaxed">{mod.desc}</p>
                </div>
                <span className="font-mono text-[10px] text-ink-400 group-hover:text-clinical-700">
                  {mod.route}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
});
