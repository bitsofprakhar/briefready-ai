import type { ReactNode } from "react";
import { Check, CircleAlert, Info, TriangleAlert } from "lucide-react";

/**
 * Shared UI primitives for BriefReady AI.
 * A small, consistent design system: status pills, inline notices, section headers,
 * empty states and labelled steps. Keeps colour semantics uniform across pages:
 *   teal = confirmed / resolved / live · amber = needs clarification / review
 *   brick = blocker / conflict / error · slate = shared / waiting · ink-muted = neutral
 */

export type Tone = "teal" | "amber" | "brick" | "slate" | "neutral" | "ink";

const TONE_PILL: Record<Tone, string> = {
  teal: "bg-teal-soft text-teal-deep border-teal-line",
  amber: "bg-amber-soft text-amber border-amber-line",
  brick: "bg-brick-soft text-brick border-brick-line",
  slate: "bg-slateblue-soft text-slateblue border-slateblue-line",
  neutral: "bg-paper-sunk text-ink-muted border-line",
  ink: "bg-ink text-paper border-ink",
};

export function Pill({
  tone = "neutral",
  children,
  className = "",
  ...rest
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
} & React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10.5px] font-semibold leading-none tracking-[0.02em] ${TONE_PILL[tone]} ${className}`}
      {...rest}
    >
      {children}
    </span>
  );
}

export type NoticeTone = "info" | "success" | "warning" | "error";

const NOTICE_TONE: Record<NoticeTone, { box: string; icon: ReactNode }> = {
  info: { box: "border-line bg-paper-raised text-ink-soft", icon: <Info className="mt-0.5 h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" /> },
  success: { box: "border-teal-line bg-teal-soft/70 text-teal-deep", icon: <Check className="mt-0.5 h-4 w-4 shrink-0 text-teal" aria-hidden="true" /> },
  warning: { box: "border-amber-line bg-amber-soft text-ink", icon: <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber" aria-hidden="true" /> },
  error: { box: "border-brick-line bg-brick-soft text-brick", icon: <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-brick" aria-hidden="true" /> },
};

export function Notice({
  tone = "info",
  children,
  action,
  className = "",
  role,
  ...rest
}: {
  tone?: NoticeTone;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
  role?: string;
} & React.HTMLAttributes<HTMLDivElement>) {
  const t = NOTICE_TONE[tone];
  return (
    <div role={role ?? (tone === "error" ? "alert" : "status")} className={`flex flex-wrap items-start justify-between gap-3 rounded-lg border px-3.5 py-2.5 text-[12.5px] leading-relaxed ${t.box} ${className}`} {...rest}>
      <span className="flex min-w-0 flex-1 items-start gap-2">
        {t.icon}
        <span className="min-w-0">{children}</span>
      </span>
      {action && <span className="flex shrink-0 flex-wrap items-center gap-1.5">{action}</span>}
    </div>
  );
}

/** A consistent section heading: eyebrow (optional) + display title + right-aligned meta/action. */
export function SectionHeader({
  id,
  eyebrow,
  title,
  meta,
  description,
  action,
  className = "",
}: {
  id?: string;
  eyebrow?: string;
  title: string;
  meta?: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`mb-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-2 ${className}`}>
      <div className="min-w-0">
        {eyebrow && <div className="eyebrow mb-1">{eyebrow}</div>}
        <h2 id={id} className="font-display text-[21px] leading-tight text-ink">
          {title}
        </h2>
        {description && <p className="mt-1 max-w-2xl text-[12.5px] leading-relaxed text-ink-muted">{description}</p>}
      </div>
      {(meta || action) && (
        <div className="flex flex-wrap items-center gap-2 text-[12px] text-ink-muted">
          {meta}
          {action}
        </div>
      )}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  className = "",
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`rounded-xl border border-dashed border-line-strong bg-paper-raised/60 px-4 py-4 ${className}`}>
      <p className="flex items-center gap-2 text-[13.5px] font-medium text-ink">
        {icon}
        {title}
      </p>
      {children && <p className="mt-1 max-w-xl text-[12.5px] leading-relaxed text-ink-muted">{children}</p>}
    </div>
  );
}

/** Small loading skeleton used for loading states (reduced-motion safe). */
export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-md bg-paper-sunk ${className}`} aria-hidden="true" />;
}

export function Spinner({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}
