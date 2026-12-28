import { ChevronDown, CircleCheck, CircleHelp, ListChecks, Quote, ShieldAlert, Sparkles } from "lucide-react";
import { useState } from "react";
import type { EvidenceSpanV3, MissingDecision, RequirementV3, SemanticCheck } from "../types/analysis";
import { CATEGORY_LABEL, QUOTE_STATUS_LABEL } from "../utils/format";
import { Pill } from "./ui";

interface Props {
  requirement: RequirementV3;
  variant: "confirmed" | "unclear";
  active: boolean;
  onSelect: () => void;
  onFocusEvidence?: (span: EvidenceSpanV3 | null) => void;
  index: number;
  /** Existing missing decisions linked to this requirement — shown as an explanation only. */
  relatedDecisions?: MissingDecision[];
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
  semantic_uncertain: "Semantic check: the wording is not specific enough to confirm.",
};

const RELATION_LABEL: Record<string, string> = {
  entails: "Supported by evidence",
  contradicts: "Conflicts with evidence",
  not_entailed: "Not supported by evidence",
  uncertain: "Uncertain",
};

const RELATION_TONE: Record<string, "teal" | "brick" | "amber"> = {
  entails: "teal",
  contradicts: "brick",
  not_entailed: "brick",
  uncertain: "amber",
};

function provenance(r: RequirementV3): string {
  const ev = r.evidence[0];
  if (!ev) return r.source_label || "";
  const label = ev.source_label || r.source_label || "";
  const loc = ev.location_label || "";
  if (label && loc && loc !== label) return `${label} · ${loc}`;
  return label || loc;
}

/**
 * Meaning verification is two separate questions:
 *   SUPPORT — does the quoted evidence entail what the requirement says?
 *   CLARITY — is the requirement specific enough to act on?
 * Vague wording is a clarity problem, never an evidence-support failure.
 */
function supportSummary(checks: SemanticCheck[]): { relation: string; tone: "teal" | "brick" | "amber" } | null {
  if (!checks.length) return null;
  // Prefer the AI verifier's verdict for support; fall back to the deterministic check.
  const ai = checks.find((c) => c.method === "ai" && c.relation !== "uncertain");
  const rules = checks.find((c) => c.method === "rules");
  const pick = ai ?? rules ?? checks[0];
  // A rule-based contradiction is exact (negation polarity); keep it if the AI said uncertain.
  const ruleContradiction = checks.find((c) => c.method === "rules" && c.relation === "contradicts");
  const relation = ruleContradiction && pick.relation === "uncertain" ? "contradicts" : pick.relation;
  return { relation, tone: RELATION_TONE[relation] ?? "amber" };
}

function claritySummary(r: RequirementV3): { label: string; tone: "teal" | "amber" } {
  const flags = new Set(r.review_flags);
  if (flags.has("optional_suggestion")) return { label: "Optional wording", tone: "amber" };
  if (flags.has("vague_wording") || flags.has("semantic_uncertain")) return { label: "Vague wording", tone: "amber" };
  if (flags.has("contradiction") || flags.has("negated_statement_as_requirement")) return { label: "Conflicting statement", tone: "amber" };
  if (r.ambiguity_terms.length > 0) return { label: `Vague: ${r.ambiguity_terms.join(", ")}`, tone: "amber" };
  return { label: "Clear", tone: "teal" };
}

const CONFLICT_FLAGS = new Set(["contradiction", "negated_statement_as_requirement", "semantic_contradiction", "semantic_not_entailed"]);

export function RequirementCard({ requirement: r, variant, active, onSelect, onFocusEvidence, index, relatedDecisions = [] }: Props) {
  const [open, setOpen] = useState(false);
  const hasFlags = r.review_flags.length > 0;
  const isConflict = variant === "unclear" && r.review_flags.some((f) => CONFLICT_FLAGS.has(f));
  const Icon = variant === "confirmed" ? CircleCheck : hasFlags ? ShieldAlert : CircleHelp;
  const iconColor = variant === "confirmed" ? "text-teal" : hasFlags ? "text-brick" : "text-amber";
  const accentColor = variant === "confirmed" ? "bg-teal" : isConflict ? "bg-brick" : "bg-amber";
  const support = supportSummary(r.semantic_checks ?? []);
  const clarity = claritySummary(r);
  const supportedAndClear = variant === "confirmed" && support?.relation === "entails" && clarity.label === "Clear";
  const showDecisionNote = supportedAndClear && relatedDecisions.length > 0;

  return (
    <article
      id={`req-${r.id}`}
      data-testid={`requirement-${r.id}`}
      className={`group relative overflow-hidden rounded-xl border bg-paper-raised transition ${
        active
          ? "border-teal shadow-lift"
          : isConflict
            ? "border-brick-line hover:border-brick/60"
            : variant === "confirmed"
              ? "border-line hover:border-teal-line"
              : "border-line hover:border-amber-line"
      }`}
    >
      <span className={`absolute inset-y-0 left-0 w-[3px] ${accentColor}`} aria-hidden="true" />
      <button type="button" onClick={onSelect} className="flex w-full items-start gap-3 px-4 pb-1.5 pt-3 text-left" aria-pressed={active}>
        <Icon className={`mt-0.5 h-[18px] w-[18px] shrink-0 ${iconColor}`} aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className="font-mono text-[11px] font-medium text-ink-faint">{r.id}</span>
            <span className="text-[14.5px] font-semibold leading-snug text-ink">{r.title}</span>
          </span>
          <span className="mt-0.5 block text-[13.5px] leading-relaxed text-ink-soft">{r.description}</span>
        </span>
      </button>

      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-4 pb-2 pl-[46px] text-[11.5px] text-ink-muted">
        <Pill tone="neutral">{CATEGORY_LABEL[r.category] ?? r.category}</Pill>
        {provenance(r) && (
          <span className="rounded bg-paper-sunk px-1.5 py-0.5 font-medium text-ink-soft" data-testid={`provenance-${r.id}`}>
            {provenance(r)}
          </span>
        )}
        {r.is_inferred && <Pill tone="amber">Inferred — not stated by client</Pill>}
        {r.ambiguity_terms.length > 0 && variant === "unclear" && (
          <Pill tone="amber">
            <Sparkles className="h-3 w-3" aria-hidden="true" /> vague: {r.ambiguity_terms.join(", ")}
          </Pill>
        )}
      </div>

      {/* Support vs clarity at a glance — keeps the default card scannable. */}
      {(support || variant === "unclear") && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 pb-2 pl-[46px]" data-testid={`verdict-${r.id}`}>
          {support && (
            <span className="inline-flex items-center gap-1.5 text-[11.5px] text-ink-soft" title="Evidence support: does the quoted evidence entail this requirement?">
              <span className="font-semibold uppercase tracking-[0.05em] text-ink-muted">Support check</span>
              <Pill tone={support.tone}>{RELATION_LABEL[support.relation] ?? support.relation}</Pill>
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 text-[11.5px] text-ink-soft" title="Clarity: is the requirement specific enough to act on?">
            <span className="font-semibold uppercase tracking-[0.05em] text-ink-muted">Clarity check</span>
            <Pill tone={clarity.tone}>{clarity.label}</Pill>
          </span>
        </div>
      )}

      {showDecisionNote && (
        <div
          className="mx-4 mb-2 ml-[46px] flex items-start gap-2 rounded-lg border border-slateblue-line/70 bg-slateblue-soft/45 px-2.5 py-2 text-[12px] leading-relaxed text-ink-soft"
          data-testid={`decision-note-${r.id}`}
        >
          <ListChecks className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slateblue" aria-hidden="true" />
          <span>
            <span className="font-semibold text-ink">Supported and clearly stated.</span> This is confirmed scope, but it still needs
            implementation decision{relatedDecisions.length === 1 ? "" : "s"}:{" "}
            {relatedDecisions.slice(0, 2).map((d) => d.title).join("; ")}
            {relatedDecisions.length > 2 ? ` and ${relatedDecisions.length - 2} more` : ""}.
          </span>
        </div>
      )}

      <div className="border-t border-line/70 bg-paper/40 px-4 py-1 pl-[46px]">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className="-ml-2 inline-flex h-7 items-center gap-1.5 rounded-md px-2 text-[12.5px] font-medium text-teal-deep transition hover:bg-teal-soft/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-teal"
        >
          <ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" />
          {open ? "Hide details" : "Why this classification?"}
        </button>

        {open && (
          <div className="mt-1 space-y-3.5 pb-3 text-[13px] leading-relaxed text-ink-soft" data-testid={`details-${r.id}`}>
            <div>
              <div className="eyebrow mb-1">Evidence</div>
              {r.source_quote ? (
                <blockquote className="flex gap-2 rounded-lg border border-line bg-paper px-3 py-2 text-[13px] italic text-ink">
                  <Quote className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
                  <span>
                    “{r.source_quote}”
                    <span className="mt-1 block text-[11.5px] not-italic text-ink-muted">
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
                  Show in source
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
                <div className="eyebrow mb-1">Semantic verification</div>
                <p className="mb-2 text-[12.5px] leading-relaxed text-ink-soft">
                  Two separate checks: <strong className="font-semibold text-ink">support</strong> asks whether the quoted evidence entails this
                  requirement; <strong className="font-semibold text-ink">clarity</strong> asks whether the wording is specific enough to act on.
                </p>
                <ul className="space-y-1.5">
                  {r.semantic_checks!.map((c, i) => (
                    <li key={i} className="rounded-lg border border-line bg-paper px-2.5 py-2">
                      <span className="flex flex-wrap items-center gap-1.5 text-[12px] font-medium text-ink">
                        <Pill tone={RELATION_TONE[c.relation] ?? "amber"}>{RELATION_LABEL[c.relation] ?? c.relation}</Pill>
                        <span className="font-normal text-ink-muted">
                          {c.method === "ai" ? "AI semantic verifier" : "deterministic check"} · confidence {Math.round(c.confidence * 100)}%
                        </span>
                        {c.optional && <Pill tone="amber">optional wording</Pill>}
                      </span>
                      {c.explanation && <span className="mt-1 block text-[12.5px] leading-relaxed text-ink-soft">{c.explanation}</span>}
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
