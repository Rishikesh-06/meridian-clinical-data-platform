import React from 'react';
import { cn } from '../utils';
import { AlertCircle } from 'lucide-react';

export function Panel({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'bg-white border border-line rounded-md',
        className
      )}
    >
      {children}
    </div>
  );
}

export function Eyebrow({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <p
      className={cn(
        'font-mono text-[11px] uppercase tracking-[0.12em] text-ink-500 font-medium',
        className
      )}
    >
      {children}
    </p>
  );
}

export function Badge({
  children,
  tone = 'neutral',
  className,
}: {
  children: React.ReactNode;
  tone?: 'neutral' | 'verified' | 'clinical' | 'warning' | 'danger';
  className?: string;
}) {
  const styles: Record<string, string> = {
    neutral: 'bg-slate-100 text-slate-700 border-slate-200',
    verified: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    clinical: 'bg-clinical-50 text-clinical-700 border-clinical-100',
    warning: 'bg-amber-50 text-amber-800 border-amber-200',
    danger: 'bg-rose-50 text-rose-800 border-rose-200',
  };
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-sm border font-mono text-[11px] font-medium',
        styles[tone],
        className
      )}
    >
      {children}
    </span>
  );
}

export function SectionHeader({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-line">
      <div className="space-y-1.5 max-w-2xl">
        <Eyebrow>{eyebrow}</Eyebrow>
        <h2 className="font-serif text-2xl sm:text-[28px] leading-tight text-ink-900 font-medium tracking-tight">
          {title}
        </h2>
        {description && (
          <p className="text-sm text-ink-500 leading-relaxed">{description}</p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

export function LoadingSkeleton({ label = 'Loading verified aggregates…' }: { label?: string }) {
  return (
    <div className="space-y-6 animate-pulse" aria-busy="true" aria-label={label}>
      <div className="h-8 w-64 bg-slate-200/80 rounded-sm" />
      <div className="h-44 bg-white border border-line rounded-md p-6">
        <div className="h-4 w-40 bg-slate-200/70 rounded-sm mb-4" />
        <div className="h-10 w-80 bg-slate-200/70 rounded-sm mb-3" />
        <div className="h-4 w-full max-w-lg bg-slate-100 rounded-sm" />
      </div>
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-24 bg-white border border-line rounded-md p-4" />
        ))}
      </div>
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <Panel className="p-6 border-rose-200 bg-rose-50/50">
      <div className="flex items-start gap-3">
        <AlertCircle className="w-5 h-5 text-rose-700 shrink-0 mt-0.5" />
        <div className="space-y-2">
          <p className="text-sm font-semibold text-rose-900">Unable to load clinical aggregate data</p>
          <p className="text-sm text-rose-800/90">{message}</p>
          {onRetry && (
            <button
              onClick={onRetry}
              className="mt-1 inline-flex items-center px-3 py-1.5 text-xs font-medium bg-white border border-rose-300 text-rose-800 rounded-sm hover:bg-rose-50 transition-colors"
            >
              Retry request
            </button>
          )}
        </div>
      </div>
    </Panel>
  );
}
