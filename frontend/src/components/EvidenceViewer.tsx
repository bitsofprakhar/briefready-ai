import { FileText, Image as ImageIcon, MessageSquareText, Paperclip, Sheet } from "lucide-react";
import { useMemo, useState } from "react";
import type { AnalysisResponseV3, EvidenceSpanV3, SourceSummary } from "../types/analysis";
import { buildHighlights, isPlain, type HighlightSegment } from "../utils/highlights";

export type HighlightKind = "confirmed" | "unclear" | "contradiction" | "exclusion";

interface Props {
  result: AnalysisResponseV3;
  activeKind: HighlightKind | null;
  activeId: string | null;
  onSelect: (kind: HighlightKind, id: string) => void;
  /** Evidence span to scroll into view (selected requirement or question link). */
  scrollTarget: EvidenceSpanV3 | null;
}

const KIND_LABEL: Record<HighlightKind, string> = {
  confirmed: "Confirmed",
  unclear: "Needs clarification",
  contradiction: "Contradiction",
  exclusion: "Excluded",
};

const SOURCE_ICON: Record<string, React.ReactNode> = {
  text: <FileText className="h-3.5 w-3.5" aria-hidden="true" />,
  pdf: <Paperclip className="h-3.5 w-3.5" aria-hidden="true" />,
  docx: <Sheet className="h-3.5 w-3.5" aria-hidden="true" />,
  transcript: <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />,
  image: <ImageIcon className="h-3.5 w-3.5" aria-hidden="true" />,
  clarification_answer: <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />,
};

function sourceKindLabel(kind: string): string {
  switch (kind) {
    case "pdf":
      return "PDF";
    case "docx":
      return "Word";
    case "image":
      return "Screenshot (OCR)";
    case "transcript":
      return "Transcript";
    case "clarification_answer":
      return "Client answer";
    default:
      return "Text";
  }
}

/**
 * Requirement sources with REAL source highlights positioned from backend spans.
 * Nothing is highlighted unless the backend verified the quote against that source's text.
 */
export function EvidenceViewer({ result, activeKind, activeId, onSelect, scrollTarget }: Props) {
  const [hover, setHover] = useState<string | null>(null);
  const hasRealSources = Boolean(result.sources && result.sources.length > 0);
  const sources: SourceSummary[] = hasRealSources
    ? result.sources!
    : [{ id: "", kind: "text", label: "Original request", text: result.original_request }];
  const [activeSourceId, setActiveSourceId] = useState<string>(sources[0]?.id ?? "");

  const activeSource = sources.find((s) => s.id === activeSourceId) ?? sources[0];
  const sourceText = activeSource?.text ?? result.original_request;
  const defaultSourceId = sources[0]?.id ?? "";

  // Only spans from the selected source are highlighted; offsets refer to that source's text.
  const segments = useMemo(() => {
    const sourceId = activeSource.id;
    // Single-source responses (legacy stateless flow) have no `sources` list; their spans all
    // refer to the original request even though the pipeline tags them with an internal id.
    const belongs = (ev: EvidenceSpanV3 | null | undefined): ev is EvidenceSpanV3 =>
      Boolean(ev) && (!hasRealSources || (ev!.source_id || defaultSourceId) === sourceId);
    return buildHighlights({
      originalText: sourceText,
      confirmed: result.confirmed_requirements
        .map((r) => ({ ...r, evidence: r.evidence.filter(belongs) }))
        .filter((r) => r.evidence.length > 0),
      unclear: result.unclear_requirements
        .map((r) => ({ ...r, evidence: r.evidence.filter(belongs) }))
        .filter((r) => r.evidence.length > 0),
      contradictions: result.contradictions.map((c) => ({
        ...c,
        evidence_a: belongs(c.evidence_a) ? c.evidence_a : null,
        evidence_b: belongs(c.evidence_b) ? c.evidence_b : null,
      })),
      exclusions: result.exclusions
        .map((e) => ({ ...e, evidence: e.evidence.filter(belongs) }))
        .filter((e) => e.evidence.length > 0),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result, activeSource.id, sourceText]);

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
  const hasHighlightInActive = segments.some((s) => !isPlain(s));
  const meta = activeSource?.meta || {};

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-paper px-5 py-2.5">
        <span className="eyebrow">Original source</span>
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

      {sources.length > 1 && (
        <div className="flex flex-wrap gap-1.5 border-b border-line bg-paper px-4 py-2" role="tablist" aria-label="Requirement sources">
          {sources.map((s) => {
            const active = s.id === activeSource.id;
            return (
              <button
                key={s.id || "original"}
                type="button"
                role="tab"
                aria-selected={active}
                data-testid={`source-tab-${s.kind}`}
                onClick={() => setActiveSourceId(s.id)}
                className={`inline-flex max-w-full items-center gap-1.5 rounded-lg border px-2 py-1.5 text-left text-[11.5px] font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-teal ${
                  active ? "border-teal bg-teal-soft text-teal-deep" : "border-line bg-paper-raised text-ink-soft hover:border-line-strong hover:text-ink"
                }`}
              >
                {SOURCE_ICON[s.kind] ?? <FileText className="h-3.5 w-3.5" aria-hidden="true" />}
                <span className="max-w-[160px] truncate">{s.label || sourceKindLabel(s.kind)}</span>
                <span className={`shrink-0 rounded px-1 py-0.5 text-[10px] ${active ? "bg-paper/60 text-teal-deep" : "bg-paper-sunk text-ink-muted"}`}>{sourceKindLabel(s.kind)}</span>
              </button>
            );
          })}
        </div>
      )}

      {activeSource?.kind === "image" && (
        <p className="border-b border-line bg-paper px-5 py-2 text-[11.5px] leading-relaxed text-ink-muted">
          Text was extracted from this screenshot with OCR. Quotes are verified against the extracted text; no image-region
          coordinates are claimed.
        </p>
      )}
      {activeSource?.kind === "transcript" && Array.isArray(meta.speakers) && (meta.speakers as string[]).length > 0 && (
        <p className="border-b border-line bg-paper px-5 py-2 text-[11.5px] leading-relaxed text-ink-muted">
          Speakers detected: {(meta.speakers as string[]).join(", ")}
        </p>
      )}

      <div className="thin-scroll min-h-0 flex-1 overflow-y-auto px-5 py-5 lg:max-h-[46vh]">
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
        {!hasHighlightInActive && sources.length > 1 && (
          <p className="mt-3 text-[12px] text-ink-muted">No verified quote from this source is highlighted in the current analysis.</p>
        )}
      </div>

      <div className="flex items-start gap-2 border-t border-line bg-paper px-5 py-2.5 text-[11.5px] leading-relaxed text-ink-muted">
        <span aria-hidden="true" className="mt-1 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-teal" />
        <span>
          Every highlight is an exact quote verified against this source by the validation engine. Unverified or missing items are never
          highlighted. Select a highlight to see its requirement.
        </span>
      </div>
    </div>
  );
}
