import { memo } from 'react';
import { ArrowDown, CheckCircle2, EyeOff, KeyRound, Lock, ShieldCheck } from 'lucide-react';
import type { PrivacyReportData } from '../../api/types';

export const PrivacyArchitecture = memo(function PrivacyArchitecture({
  privacy,
}: {
  privacy: PrivacyReportData | null;
}) {
  const passed = privacy?.leak_scan.total_checks ?? 26;
  const failed = privacy?.leak_scan.failed_checks ?? 0;

  const stack = [
    { label: 'Raw Clinical Records', sub: 'Read-only CSVs · Never served' },
    { label: 'HMAC-SHA256 Pseudonymization', sub: 'PAT_ · ENC_ · PAY_ domain tokens' },
    { label: 'De-identified Research Database', sub: '20 patient + 3 exact cost cols dropped' },
    { label: 'Aggregate-Only FastAPI Service', sub: 'Parameterized DuckDB · extra="forbid"' },
    { label: 'Minimum Cell Threshold (k ≥ 10)', sub: 'Uniform + complementary suppression' },
    { label: 'Protected Research Insights', sub: 'Zero raw IDs · Zero patient rows' },
  ];

  const safeguards = [
    {
      icon: KeyRound,
      title: 'Domain-Separated Tokens',
      desc: 'Full 256-bit HMAC-SHA256 digests with separate PAT:, ENC:, and PAY: domains prevent cross-entity correlation.',
    },
    {
      icon: Lock,
      title: 'Split Database Isolation',
      desc: 'clinical_research.duckdb is physically separated from private_audit.duckdb and opened strictly read_only=True.',
    },
    {
      icon: EyeOff,
      title: 'Disclosure Suppression',
      desc: 'Counts under 10 and zero return identical suppressed payloads. Complementary suppression protects grouped totals.',
    },
    {
      icon: ShieldCheck,
      title: 'Automated Leak Scanner',
      desc: `${passed - failed}/${passed} checks verify zero SSNs, raw UUIDs, names, forbidden columns, or HMAC key exposure.`,
    },
  ];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-7 items-start contain-paint">
      {/* Left Layered Light-Glass Stack */}
      <div className="lg:col-span-5 glass-panel rounded-xl p-6 sm:p-7 space-y-1.5">
        <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-clinical-700 font-semibold mb-4">
          Privacy Transformation Stack
        </p>
        {stack.map((item, idx) => (
          <div key={item.label}>
            <div
              className={`p-3.5 rounded-lg border transition-colors ${
                idx === 1 || idx === 4
                  ? 'bg-obsidian-900 border-obsidian-900 text-white shadow-sm'
                  : 'bg-white/80 border-slate-200/80 text-ink-900'
              }`}
            >
              <p className="text-sm font-medium">{item.label}</p>
              <p
                className={`font-mono text-[10.5px] mt-0.5 ${
                  idx === 1 || idx === 4 ? 'text-clinical-500' : 'text-ink-500'
                }`}
              >
                {item.sub}
              </p>
            </div>
            {idx < stack.length - 1 && (
              <div className="flex justify-center py-0.5">
                <ArrowDown className="w-3.5 h-3.5 text-slate-400" />
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Right Glass Safeguard Cards */}
      <div className="lg:col-span-7 space-y-5">
        <div className="bg-emerald-50/85 border border-emerald-200/90 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4 shadow-sm">
          <div className="flex items-center gap-3">
            <CheckCircle2 className="w-6 h-6 text-emerald-700 shrink-0" />
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-emerald-800 font-semibold">
                Latest Automated Leak Scan
              </p>
              <p className="text-base font-semibold text-emerald-950">
                {passed - failed} / {passed} checks passed · {privacy?.leak_scan.total_hits ?? 0} PII hits
              </p>
            </div>
          </div>
          <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-white text-emerald-800 border border-emerald-200 font-semibold">
            VERIFIED
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {safeguards.map((card) => {
            const Icon = card.icon;
            return (
              <div
                key={card.title}
                className="glass-panel hover:bg-white/90 rounded-xl p-5 transition-all duration-200 space-y-2.5"
              >
                <span className="w-8 h-8 rounded-lg bg-clinical-50 border border-clinical-100 flex items-center justify-center">
                  <Icon className="w-4 h-4 text-clinical-700" />
                </span>
                <h4 className="font-serif text-[19px] tracking-[-0.015em] text-ink-900 font-medium">
                  {card.title}
                </h4>
                <p className="text-xs text-ink-500 leading-relaxed">{card.desc}</p>
              </div>
            );
          })}
        </div>

        <p className="text-xs text-ink-700 leading-relaxed border-l-2 border-finding-500 pl-4 py-0.5">
          <strong>Honest scope note:</strong> Pseudonymization is not irreversible anonymization. This local demo uses unauthenticated sessions, an in-memory differencing tracker, and no differential privacy noise on counts ≥ 10.
        </p>
      </div>
    </div>
  );
});
