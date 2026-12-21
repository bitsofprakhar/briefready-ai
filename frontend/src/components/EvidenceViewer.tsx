import { useMemo, useState } from "react";
import type { AnalysisResponse, EvidenceSpan } from "../types/analysis";
import { buildHighlights, isPlain, type HighlightSegment } from "../utils/highlights";

export type HighlightKind = "confirmed" | "unclear" | "contradiction" | "exclusion";

interface Props {
  result: AnalysisResponse;
  activeKind: HighlightKind | null;
  activeId: string | null;
  onSelect: (kind: HighlightKind, id: string) => void;
  /** Evidence span to scroll into view (selected requirement or question link). */
  scrollTarget: EvidenceSpan | null;
}

const KIND_LABEL: Record<HighlightKind, string> = {
  confirmed: "Confirmed",
  unclear: "Needs clarification",
  contradiction: "Contradiction",
  exclusion: "Excluded",
};

/**
 * Original client request with REAL source highlights positioned from backend spans.
 * Nothing is highlighted unless the backend verified the quote against this text.
 */
export function EvidenceViewer({ result, activeKind, activeId, onSelect, scrollTarget }: Props) {
  const [hover, setHover] = useState<string | null>(null);

  const segments = useMemo(
    () =>
      buildHighlights({
        originalText: result.original_request,
        confirmed: result.confirmed_requirements,
        unclear: result.unclear_requirements,
        contradictions: result.contradictions,
        exclusions: result.exclusions,
      }),
    [result],
  );

  const isActive = (seg: HighlightSegment) => {
    if (!activeId || isPlain(seg)) return false;
    return seg.ids.includes(activeId) || (activeKind === "contradiction" && seg.kind === "contradiction" && activeId.startsWith("Q-"));
  };

  const titleFor = (seg: HighlightSegment): string => {
    if (isPlain(seg)) return "";
    const parts: string[] = [];
    for (const id of seg.ids) {
      const c = result.confirmed_requirements.find((r) => r.id === id);
      const u = result.unclear_requirements.find((r) => r.id === id);
      const ex = result.exclusions.find((e) => e.id === id);
      const con = result.contradictions.find((x) => x.id === id);
      if (c) parts.push(`Confirmed · ${c.id} ${c.title}`);
      else if (u) parts.push(`Needs clarification · ${u.id} ${u.title}`);
      else if (ex) parts.push(`Excluded · ${ex.title}`);
      else if (con) parts.push(`Contradiction · ${con.title}`);
    }
    if (seg.partial) parts.push("Only part of the AI quote matched — highlight shows the verified fragment");
    return parts.join("\n");
  };

  const handleClick = (seg: HighlightSegment) => {
    if (isPlain(seg)) return;
    // Prefer the requirement/exclusion that was clicked; contradiction only if nothing else.
    const reqId = seg.ids.find((id) => id.startsWith("R"));
    const exId = seg.ids.find((id) => id.startsWith("EX"));
    const conId = seg.ids.find((id) => id.startsWith("CON"));
    if (reqId) {
      const kind: HighlightKind = result.confirmed_requirements.some((r) => r.id === reqId) ? "confirmed" : "unclear";
      onSelect(kind, reqId);
    } else if (exId) {
      onSelect("exclusion", exId);
    } else if (conId) {
      onSelect("contradiction", conId);
    }
  };

  const usedKinds = new Set(segments.filter((s) => !isPlain(s)).map((s) => s.kind));

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
        <span className="eyebrow">Original client request</span>
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-ink-muted">
          {usedKinds.has("confirmed") && (
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2 w-4 rounded-sm border-b-[1.5px] border-teal bg-teal/15" /> Confirmed
            </span>
          )}
          {usedKinds.has("unclear") && (
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2 w-4 rounded-sm border-b-[1.5px] border-dashed border-amber bg-amber/15" /> Unclear
            </span>
          )}
          {usedKinds.has("contradiction") && (
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2 w-4 rounded-sm border-b-[1.5px] border-brick bg-brick/15" /> Contradiction
            </span>
          )}
          {usedKinds.has("exclusion") && (
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2 w-4 rounded-sm border-b-[1.5px] border-ink-muted bg-ink-muted/10" /> Excluded
            </span>
          )}
        </div>
      </div>

      <div className="thin-scroll flex-1 overflow-y-auto px-5 py-5">
        <p className="whitespace-pre-wrap font-sans text-[15px] leading-[1.85] text-ink">
          {segments.map((seg, i) => {
            if (isPlain(seg)) return <span key={i}>{seg.text}</span>;
            const active = isActive(seg);
            const cls = `ev-hl ev-${seg.kind} ${active ? "is-active" : ""}`;
            return (
              <mark
                key={i}
                className={cls}
                title={titleFor(seg)}
                data-testid={`evidence-${seg.primaryId}`}
                data-active={active ? "true" : "false"}
                data-span-start={seg.start}
                data-span-end={seg.end}
                data-evidence-target={scrollTarget && scrollTarget.start === seg.start && scrollTarget.end === seg.end ? "true" : undefined}
                tabIndex={0}
                role="button"
                aria-label={titleFor(seg)}
                aria-pressed={active}
                onClick={() => handleClick(seg)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    handleClick(seg);
                  }
                }}
                onMouseEnter={() => setHover(`${seg.primaryId}`)}
                onMouseLeave={() => setHover(null)}
              >
                {seg.text}
              </mark>
            );
          })}
        </p>
        {hover && <span className="sr-only">{KIND_LABEL[segments.find((s) => s.primaryId === hover)?.kind ?? "confirmed"]}</span>}
      </div>

      <div className="border-t border-line px-5 py-2.5 text-[11.5px] leading-relaxed text-ink-muted">
        Every highlight is anchored to an exact quote verified by the Python validation engine against this text. Unverified or missing
        items are never highlighted. Select any highlight to see its requirement on the right.
      </div>
    </div>
  );
}
