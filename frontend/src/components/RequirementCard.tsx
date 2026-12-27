import { ChevronDown, CircleCheck, CircleHelp, Quote, ShieldAlert, Sparkles } from "lucide-react";
import { useState } from "react";
import type { EvidenceSpanV3, RequirementV3 } from "../types/analysis";
import { CATEGORY_LABEL, QUOTE_STATUS_LABEL } from "../utils/format";

interface Props {
  requirement: RequirementV3;
  variant: "confirmed" | "unclear";
  active: boolean;
  onSelect: () => void;
  onFocusEvidence?: (span: EvidenceSpanV3 | null) => void;
  index: number;
}

const FLAG_TEXT: Record<string, string> = {
  quote_partial: "Only part of the proposed quote exists in the request.",
  quote_fabricated: "The proposed quote does not exist in the request.",
  no_evidence: "No source quote was given — this is an inference.",
  numeric_not_in_evidence: "Numbers in the description are not in the quote.",
  possible_negation_dropped: "The quote is negated but the interpretation is not.",
  negation_without_evidence: "The interpretation negates something the quote does not.",
  negated_statement_as_requirement: "The quote says something is NOT wanted.",
  unsupported_addition: "The description adds detail the client did not state.",
  vague_wording: "Contains vague wording that needs a concrete decision.",
  contradiction: "Conflicts with another statement in the request.",
  ai_meta_instruction: "Instruction aimed at the AI — not a project requirement.",
  optional_suggestion: "Tentative/optional wording — not a confirmed requirement.",
  semantic_contradiction: "Semantic check: the interpretation conflicts with the evidence.",
  semantic_not_entailed: "Semantic check: the evidence does not support the full interpretation.",
  semantic_uncertain: "Semantic check: the meaning is uncertain.",
};

const RELATION_LABEL: Record<string, string> = {
  entails: "Supported by evidence",
  contradicts: "Conflicts with evidence",
  not_entailed: "Not supported by evidence",
  uncertain: "Uncertain",
};

function provenance(r: RequirementV3): string {
  const ev = r.evidence[0];
  if (!ev) return r.source_label || "";
  const label = ev.source_label || r.source_label || "";
  const loc = ev.location_label || "";
  if (label && loc && loc !== label) return `${label} · ${loc}`;
  return label || loc;
}

export function RequirementCard({ requirement: r, variant, active, onSelect, onFocusEvidence, index }: Props) {
  const [open, setOpen] = useState(false);
  const hasFlags = r.review_flags.length > 0;
  const Icon = variant === "confirmed" ? CircleCheck : hasFlags ? ShieldAlert : CircleHelp;
  const iconColor = variant === "confirmed" ? "text-teal" : hasFlags ? "text-brick" : "text-amber";

  return (
    <article
      id={`req-${r.id}`}
      data-testid={`requirement-${r.id}`}
      className={`group relative rounded-xl border transition ${
        active ? "border-teal bg-paper-raised shadow-lift" : "border-line bg-paper-raised hover:border-line-strong"
      }`}
    >
      <button
        type="button"
        onClick={onSelect}
        className="flex w-full items-start gap-3 px-4 pb-2 pt-3.5 text-left"
        aria-pressed={active}
      >
        <Icon className={`mt-0.5 h-[18px] w-[18px] shrink-0 ${iconColor}`} aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className="font-mono text-[11px] font-medium text-ink-faint">{r.id}</span>
            <span className="text-[14.5px] font-semibold leading-snug text-ink">{r.title}</span>
          </span>
          <span className="mt-1 block text-[13.5px] leading-relaxed text-ink-soft">{r.description}</span>
        </span>
      </button>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 pb-3 pl-[44px] text-[11px] text-ink-muted">
        <span className="rounded bg-paper-sunk px-1.5 py-0.5 font-medium text-ink-soft">{CATEGORY_LABEL[r.category] ?? r.category}</span>
        {provenance(r) && (
          <span className="rounded bg-paper-sunk px-1.5 py-0.5 font-medium text-ink-muted" data-testid={`provenance-${r.id}`}>
            {provenance(r)}
          </span>
        )}
        {r.is_inferred && <span className="font-medium text-amber">Inferred — not stated by client</span>}
        {r.ambiguity_terms.length > 0 && (
          <span className="inline-flex items-center gap-1 font-medium text-amber">
            <Sparkles className="h-3 w-3" aria-hidden="true" /> vague: {r.ambiguity_terms.join(", ")}
          </span>
        )}
        {hasFlags && variant === "unclear" && (
          <span className="font-medium text-brick">
            {r.review_flags.map((f) => FLAG_TEXT[f] ?? f).find((t) => t)}
          </span>
        )}
        {!hasFlags && r.proposed_classification === "unclear" && <span>AI proposed: unclear</span>}
      </div>

      <div className="border-t border-line/70 px-4 py-2 pl-[44px]">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className="btn-quiet -ml-2"
        >
          <ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" />
          {open ? "Hide details" : "Why this classification?"}
        </button>

        {open && (
          <div className="mt-1 space-y-3 pb-3 text-[12.5px] leading-relaxed text-ink-soft" data-testid={`details-${r.id}`}>
            <div>
              <div className="eyebrow mb-1">Evidence</div>
              {r.source_quote ? (
                <blockquote className="flex gap-2 rounded-lg border border-line bg-paper px-3 py-2 text-[13px] italic text-ink">
                  <Quote className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
                  <span>
                    “{r.source_quote}”
                    <span className="mt-1 block text-[11px] not-italic text-ink-muted">
                      {QUOTE_STATUS_LABEL[r.quote_status] ?? r.quote_status}
                      {r.evidence.length > 0 && ` · characters ${r.evidence[0].start}–${r.evidence[0].end}`}
                      {r.evidence.length > 0 && (r.evidence[0].source_label || r.evidence[0].location_label) && (
                        <> · {[r.evidence[0].source_label, r.evidence[0].location_label].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join(" · ")}</>
                      )}
                      {r.evidence.length > 0 && r.evidence[0].speaker ? ` · speaker: ${r.evidence[0].speaker}` : ""}
                    </span>
                  </span>
                </blockquote>
              ) : (
                <p className="text-ink-muted">No verified quote. {r.quote_status === "fabricated" ? "The AI's proposed quote was rejected." : "This is an inference."}</p>
              )}
              {r.evidence.length > 0 && onFocusEvidence && (
                <button type="button" className="btn-quiet mt-1 -ml-2 text-teal" onClick={() => onFocusEvidence(r.evidence[0])}>
                  Show in original request
                </button>
              )}
            </div>

            <div>
              <div className="eyebrow mb-1">Classification</div>
              <ul className="list-disc space-y-1 pl-4 marker:text-ink-faint">
                {r.classification_reasons.map((reason, i) => (
                  <li key={i}>{reason}</li>
                ))}
              </ul>
              {r.rationale && <p className="mt-1.5 text-ink-muted">AI rationale: {r.rationale}</p>}
              <p className="mt-1.5 text-[11.5px] text-ink-muted">
                AI proposed: <span className="font-medium text-ink-soft">{r.proposed_classification}</span> · Final:{" "}
                <span className="font-medium text-ink-soft">{r.final_classification}</span>
              </p>
            </div>

            {(r.semantic_checks?.length ?? 0) > 0 && (
              <div data-testid={`semantic-${r.id}`}>
                <div className="eyebrow mb-1">Meaning verification</div>
                <ul className="space-y-1.5">
                  {r.semantic_checks!.map((c, i) => (
                    <li key={i} className="rounded-lg border border-line bg-paper px-2.5 py-1.5">
                      <span className="flex flex-wrap items-center gap-2 text-[11.5px] font-medium text-ink">
                        <span className={c.relation === "entails" ? "text-teal-deep" : c.relation === "contradicts" || c.relation === "not_entailed" ? "text-brick" : "text-amber"}>
                          {RELATION_LABEL[c.relation] ?? c.relation}
                        </span>
                        <span className="font-normal text-ink-muted">
                          {c.method === "ai" ? "AI semantic verifier" : "deterministic semantic check"} · confidence {Math.round(c.confidence * 100)}%
                        </span>
                        {c.optional && <span className="text-amber">optional wording</span>}
                      </span>
                      {c.explanation && <span className="mt-0.5 block text-[12px] leading-relaxed text-ink-soft">{c.explanation}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {r.constraints.length > 0 && (
              <div>
                <div className="eyebrow mb-1">Constraints</div>
                <ul className="list-disc space-y-1 pl-4 marker:text-ink-faint">
                  {r.constraints.map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              </div>
            )}
            {hasFlags && (
              <div>
                <div className="eyebrow mb-1">Validation flags</div>
                <ul className="space-y-1">
                  {r.review_flags.map((f) => (
                    <li key={f} className="flex items-start gap-1.5">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brick/70" aria-hidden="true" />
                      <span>{FLAG_TEXT[f] ?? f}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
      <span className="sr-only">{`Requirement ${index + 1}`}</span>
    </article>
  );
}
