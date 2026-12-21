export interface HighlightSegment {
  start: number;
  end: number;
  text: string;
  kind: "confirmed" | "unclear" | "contradiction" | "exclusion";
  ids: string[];
  primaryId: string;
  /** For partial quotes: only part of the quote was verified — highlight as uncertain. */
  partial?: boolean;
}

export interface HighlightInput {
  originalText: string;
  confirmed: { id: string; evidence: { start: number; end: number }[] }[];
  unclear: { id: string; evidence: { start: number; end: number }[]; review_flags?: string[]; quote_status?: string }[];
  contradictions: { id: string; evidence_a: { start: number; end: number } | null; evidence_b: { start: number; end: number } | null }[];
  exclusions: { id: string; evidence: { start: number; end: number }[] }[];
}

/**
 * Build non-overlapping highlight segments against the ORIGINAL request text.
 * Only spans actually returned by the backend are used — nothing is fabricated.
 * Priority when spans overlap: contradiction > confirmed > exclusion > unclear.
 */
export function buildHighlights(input: HighlightInput): HighlightSegment[] {
  const len = input.originalText.length;
  const raw: HighlightSegment[] = [];
  const clamp = (s: number, e: number) => Math.max(0, Math.min(len, s)) < Math.max(0, Math.min(len, e));

  for (const c of input.contradictions) {
    for (const ev of [c.evidence_a, c.evidence_b]) {
      if (ev && clamp(ev.start, ev.end)) {
        raw.push({
          start: ev.start,
          end: ev.end,
          text: input.originalText.slice(ev.start, ev.end),
          kind: "contradiction",
          ids: [c.id],
          primaryId: c.id,
        });
      }
    }
  }
  for (const r of input.confirmed) {
    for (const ev of r.evidence) {
      if (clamp(ev.start, ev.end)) {
        raw.push({ start: ev.start, end: ev.end, text: input.originalText.slice(ev.start, ev.end), kind: "confirmed", ids: [r.id], primaryId: r.id });
      }
    }
  }
  for (const ex of input.exclusions) {
    for (const ev of ex.evidence) {
      if (clamp(ev.start, ev.end)) {
        raw.push({ start: ev.start, end: ev.end, text: input.originalText.slice(ev.start, ev.end), kind: "exclusion", ids: [ex.id], primaryId: ex.id });
      }
    }
  }
  for (const r of input.unclear) {
    for (const ev of r.evidence) {
      if (clamp(ev.start, ev.end)) {
        raw.push({
          start: ev.start,
          end: ev.end,
          text: input.originalText.slice(ev.start, ev.end),
          kind: "unclear",
          ids: [r.id],
          primaryId: r.id,
          partial: (r.review_flags ?? []).includes("quote_partial") || r.quote_status === "partial",
        });
      }
    }
  }

  const rank: Record<HighlightSegment["kind"], number> = { contradiction: 0, confirmed: 1, exclusion: 2, unclear: 3 };
  raw.sort((a, b) => rank[a.kind] - rank[b.kind] || b.end - b.start - (a.end - a.start));

  const accepted: HighlightSegment[] = [];
  for (const seg of raw) {
    const overlapping = accepted.filter((a) => seg.start < a.end && a.start < seg.end);
    if (overlapping.length === 0) {
      accepted.push({ ...seg });
    } else {
      // Merge links into the higher-priority existing segment instead of drawing overlaps.
      for (const a of overlapping) {
        for (const id of seg.ids) if (!a.ids.includes(id)) a.ids.push(id);
      }
    }
  }
  accepted.sort((a, b) => a.start - b.start);

  // Fill gaps with plain text segments
  const out: HighlightSegment[] = [];
  let cursor = 0;
  for (const seg of accepted) {
    if (seg.start > cursor) {
      out.push({ start: cursor, end: seg.start, text: input.originalText.slice(cursor, seg.start), kind: "confirmed", ids: [], primaryId: "", partial: undefined });
    }
    out.push(seg);
    cursor = seg.end;
  }
  if (cursor < len) {
    out.push({ start: cursor, end: len, text: input.originalText.slice(cursor, len), kind: "confirmed", ids: [], primaryId: "" });
  }
  return out;
}

export function isPlain(seg: HighlightSegment): boolean {
  return seg.ids.length === 0;
}
