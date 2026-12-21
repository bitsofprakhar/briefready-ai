import type { AnalysisResponse, ClarificationQuestion, Priority } from "../types/analysis";

export const PRIORITY_LABEL: Record<Priority, string> = {
  blocker: "Blocker",
  high: "High",
  medium: "Medium",
};

export const CATEGORY_LABEL: Record<string, string> = {
  functional: "Functional",
  non_functional: "Non-functional",
  content: "Content",
  design: "Design",
  technical: "Technical",
  integration: "Integration",
  commerce: "Commerce",
  authentication: "Authentication",
  admin: "Admin",
  seo_marketing: "SEO & marketing",
  legal_compliance: "Legal & compliance",
  timeline: "Timeline",
  other: "Other",
};

export const QUESTION_KIND_LABEL: Record<ClarificationQuestion["kind"], string> = {
  contradiction: "Contradiction",
  missing_decision: "Missing decision",
  unclear_requirement: "Unclear requirement",
  open_question: "Open question",
};

export const QUOTE_STATUS_LABEL: Record<string, string> = {
  verified: "Exact match in request",
  normalized: "Match (spacing/case ignored)",
  partial: "Only part of the quote exists",
  fabricated: "Quote not found in request",
  absent: "No quote provided (inferred)",
  not_applicable: "Not applicable",
};

/** Plain-text version of the prioritised questions for sharing with a client. */
export function formatQuestionsForCopy(questions: ClarificationQuestion[], title?: string): string {
  const lines: string[] = [];
  lines.push(title ? `Clarification questions — ${title}` : "Clarification questions");
  lines.push("");
  const groups: Priority[] = ["blocker", "high", "medium"];
  let n = 0;
  for (const p of groups) {
    const qs = questions.filter((q) => q.priority === p);
    if (qs.length === 0) continue;
    lines.push(`${PRIORITY_LABEL[p].toUpperCase()}`);
    for (const q of qs) {
      n += 1;
      lines.push(`${n}. ${q.question}`);
      if (q.why_it_matters) lines.push(`   Why it matters: ${q.why_it_matters}`);
    }
    lines.push("");
  }
  return lines.join("\n").trim() + "\n";
}

/** Copy-to-clipboard with a fallback for browsers without the async clipboard API. */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to legacy path
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

export function formatNumber(n: number): string {
  return new Intl.NumberFormat("en-IN").format(n);
}

export function formatBudget(res: AnalysisResponse): string {
  const b = res.budget;
  if (!b.mentioned) return "Not specified";
  if (b.amount_text) return b.amount_text + (b.is_flexible && b.is_flexible_verified !== false ? " · flexible" : "");
  if (b.amount_min != null || b.amount_max != null) {
    const lo = b.amount_min != null ? formatNumber(b.amount_min) : "?";
    const hi = b.amount_max != null ? formatNumber(b.amount_max) : "?";
    return `${b.currency} ${lo}–${hi}`.trim();
  }
  return "Mentioned — amount unclear";
}

export function formatTimeline(res: AnalysisResponse): string {
  const t = res.timeline;
  if (!t.mentioned) return "Not specified";
  const parts: string[] = [];
  if (t.deadline_text) parts.push(t.deadline_text);
  if (t.duration_text && !t.deadline_text) parts.push(t.duration_text);
  const text = parts.join(" · ") || "Mentioned — date unclear";
  if (t.is_event_anchored) return text + " · exact date to confirm";
  if (t.deadline_iso) return text + " · fixed";
  return text;
}

export interface LocalDraft {
  title: string;
  markdown: string;
  editedAt: string;
}

export function draftStorageKey(requestId: string): string {
  return `briefready:draft:${requestId}`;
}

/**
 * Stable key for a draft: derived from the request text so that re-analysing the same request
 * (after a reload or a fresh analysis) restores the edits, instead of depending on the random
 * per-analysis request id.
 */
export function requestFingerprint(text: string): string {
  const normalized = text.trim().replace(/\s+/g, " ");
  let hash = 0x811c9dc5;
  for (let i = 0; i < normalized.length; i++) {
    hash ^= normalized.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  const hex = (hash >>> 0).toString(16).padStart(8, "0");
  return `${hex}-${normalized.length}`;
}

export function saveDraft(requestId: string, draft: LocalDraft): void {
  try {
    localStorage.setItem(draftStorageKey(requestId), JSON.stringify(draft));
  } catch {
    // storage may be unavailable (private mode) — editing still works in memory
  }
}

export function loadDraft(requestId: string): LocalDraft | null {
  try {
    const raw = localStorage.getItem(draftStorageKey(requestId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as LocalDraft;
    if (typeof parsed.title === "string" && typeof parsed.markdown === "string") return parsed;
  } catch {
    // ignore corrupt drafts
  }
  return null;
}

export function clearDraft(requestId: string): void {
  try {
    localStorage.removeItem(draftStorageKey(requestId));
  } catch {
    // ignore
  }
}
