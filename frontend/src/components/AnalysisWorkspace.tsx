import { ArrowRight, Copy, Check, MessageCircleQuestion, ShieldAlert, ListChecks, CircleDot, Info, TriangleAlert, ChevronDown } from "lucide-react";
import type { ClarificationQuestion } from "../types/analysis";
import { useEffect, useMemo, useState } from "react";
import type { AnalysisResponseV3, Contradiction, EvidenceSpanV3, MissingDecision, ProjectQuestion, RequirementV3 } from "../types/analysis";
import { useCopy } from "../hooks/useCopy";
import { CATEGORY_LABEL, QUESTION_KIND_LABEL, formatBudget, formatQuestionsForCopy, formatTimeline } from "../utils/format";
import { EvidenceViewer, type HighlightKind } from "./EvidenceViewer";
import { PriorityChip } from "./PriorityChip";
import { RequirementCard } from "./RequirementCard";
import { EmptyState, Pill, SectionHeader } from "./ui";

interface Props {
  result: AnalysisResponseV3;
  onOpenBrief: () => void;
  onNewRequest: () => void;
  /** Round 3: project question statuses (matched by question_key), selection and share controls. */
  projectQuestions?: ProjectQuestion[];
  selectedQuestionIds?: Set<string>;
  onToggleQuestion?: (id: string) => void;
  sharePanel?: React.ReactNode;
  /** Existing project sources list + "Add more evidence" form, rendered in the context sidebar. */
  sourcesPanel?: React.ReactNode;
}

export function AnalysisWorkspace({ result, onOpenBrief, onNewRequest, projectQuestions, selectedQuestionIds, onToggleQuestion, sharePanel, sourcesPanel }: Props) {
  const [activeKind, setActiveKind] = useState<HighlightKind | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [scrollTarget, setScrollTarget] = useState<EvidenceSpanV3 | null>(null);
  const [openContradictions, setOpenContradictions] = useState<Set<string>>(new Set());

  const confirmed = result.confirmed_requirements;
  const unclear = result.unclear_requirements;
  const missing = result.missing_decisions;
  const contradictions = result.contradictions;
  const questions = result.questions;

  const selectRequirement = (r: RequirementV3, kind: "confirmed" | "unclear") => {
    if (activeId === r.id) {
      setActiveId(null);
      setActiveKind(null);
      setScrollTarget(null);
      return;
    }
    setActiveId(r.id);
    setActiveKind(kind);
    setScrollTarget(r.evidence[0] ?? null);
  };

  const selectContradiction = (c: Contradiction) => {
    setActiveId(c.id);
    setActiveKind("contradiction");
    setScrollTarget(c.evidence_a ?? null);
    setOpenContradictions((prev) => new Set(prev).add(c.id));
  };

  const selectMissing = (m: MissingDecision) => {
    // Missing decisions have no evidence. Never fabricate a highlight — instead clear any active
    // highlight and scroll to the Decision Centre, which lists the question for this decision.
    setActiveId(m.id);
    setActiveKind(null);
    setScrollTarget(null);
    document.getElementById("decision-centre")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const blockerCount = questions.filter((q) => q.priority === "blocker").length;
  const highCount = questions.filter((q) => q.priority === "high").length;
  const mediumCount = questions.filter((q) => q.priority === "medium").length;
  const errorWarnings = result.validation_warnings.filter((w) => w.severity === "error");
  const otherWarnings = result.validation_warnings.filter((w) => w.severity !== "error");

  // Compact project context metrics — derived only from the current project state.
  const openStatuses = new Set(["resolved", "withdrawn", "superseded"]);
  const hasProjectQuestions = Boolean(projectQuestions && projectQuestions.length > 0);
  const openQuestions = hasProjectQuestions
    ? projectQuestions!.filter((q) => !openStatuses.has(q.status)).length
    : questions.length;
  const openBlockers = hasProjectQuestions
    ? projectQuestions!.filter((q) => q.priority === "blocker" && !openStatuses.has(q.status)).length
    : blockerCount;
  const hasOpenClarification = openQuestions > 0;

  const navItems = useMemo(() => {
    const items: Array<{ id: string; label: string; target: string }> = [{ id: "overview", label: "Overview", target: "overview" }];
    if (confirmed.length > 0) items.push({ id: "confirmed", label: "Confirmed Scope", target: "confirmed-scope" });
    if (unclear.length > 0) items.push({ id: "unclear", label: "Needs Clarification", target: "unclear-scope" });
    if (contradictions.length > 0) items.push({ id: "contradictions", label: "Contradictions", target: "contradictions-scope" });
    if (missing.length > 0) items.push({ id: "missing", label: "Missing Decisions", target: "missing-scope" });
    if (questions.length > 0) items.push({ id: "clarification", label: "Client Clarification", target: "decision-centre" });
    return items;
  }, [confirmed.length, unclear.length, contradictions.length, missing.length, questions.length]);

  const missingByRequirement = useMemo(() => {
    const map = new Map<string, MissingDecision[]>();
    for (const m of missing) {
      for (const rid of m.related_requirement_ids) {
        const list = map.get(rid) ?? [];
        list.push(m);
        map.set(rid, list);
      }
    }
    return map;
  }, [missing]);

  return (
    <div className="mx-auto max-w-page px-4 pb-24 pt-6 sm:px-6 lg:px-10">
      {/* Project header */}
      <section id="overview" className="mb-5 scroll-mt-32">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 max-w-3xl">
            <div className="mb-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11.5px] text-ink-muted">
              <span className="eyebrow !tracking-[0.14em]">Analysis workspace</span>
              <span aria-hidden="true">·</span>
              <span>{result.project.template_name || result.project.project_type_label}</span>
              {result.request_id && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="font-mono text-[11px]">{result.request_id}</span>
                </>
              )}
            </div>
            <h1 className="font-display text-[30px] font-medium leading-tight tracking-tight text-ink sm:text-[36px]">
              {result.project.title}
            </h1>
            <p className="mt-2 max-w-2xl text-[15.5px] leading-relaxed text-ink-soft">
              {result.project.objective || result.project.summary}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn-ghost" onClick={onNewRequest}>
              New request
            </button>
            <button type="button" className="btn-primary" onClick={onOpenBrief}>
              Open brief editor
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Facts band — plain language, no numeric status cards */}
        <dl className="mt-5 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line lg:grid-cols-4">
          <Fact label="Budget" value={formatBudget(result)} sub={result.budget.source_quote} tone={result.budget.mentioned ? "normal" : "missing"} />
          <Fact label="Timeline" value={formatTimeline(result)} sub={result.timeline.source_quote} tone={result.timeline.mentioned ? "normal" : "missing"} />
          <Fact
            label="Confirmed scope"
            value={confirmed.length === 0 ? "Nothing confirmed yet" : `${confirmed.length} requirement${confirmed.length === 1 ? "" : "s"}`}
            sub={confirmed.length === 0 ? "Resolve the questions below first" : "Each backed by an exact quote"}
            tone={confirmed.length === 0 ? "missing" : "good"}
          />
          <Fact
            label="Open decisions"
            value={questions.length === 0 ? "No open questions" : `${questions.length} question${questions.length === 1 ? "" : "s"}`}
            sub={blockerCount > 0 ? `${blockerCount} blocker${blockerCount === 1 ? "" : "s"} must be answered first` : `${highCount} high · ${mediumCount} medium`}
            tone={blockerCount > 0 ? "alert" : "normal"}
          />
        </dl>
      </section>

      {/* Warnings */}
      {(errorWarnings.length > 0 || otherWarnings.length > 0) && (
        <section className="mb-5 space-y-2" aria-label="Validation notes">
          {errorWarnings.map((w, i) => (
            <div key={`e-${i}`} className="flex items-start gap-2 rounded-lg border border-brick-line bg-brick-soft px-3 py-2 text-[12.5px] text-brick">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                <strong className="font-semibold">Validation rejected an AI claim.</strong> {w.message}
              </span>
            </div>
          ))}
          {otherWarnings.length > 0 && (
            <details className="group rounded-lg border border-line bg-paper-raised px-3 py-2 text-[12.5px] text-ink-soft">
              <summary className="flex cursor-pointer list-none items-center gap-2 font-medium text-ink">
                <Info className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                {otherWarnings.length} validation note{otherWarnings.length === 1 ? "" : "s"} — what the checks adjusted
                <span className="ml-auto text-[11px] text-ink-muted group-open:hidden">show</span>
              </summary>
              <ul className="mt-2 space-y-1.5 border-t border-line pt-2">
                {otherWarnings.map((w, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <CircleDot className="mt-1 h-2.5 w-2.5 shrink-0 text-ink-faint" aria-hidden="true" />
                    <span>{w.message}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      {/* Sticky section navigation */}
      <SectionNav items={navItems} onOpenBrief={onOpenBrief} />

      {/* Split panel */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: sticky project context sidebar */}
        <aside
          className="thin-scroll space-y-4 lg:sticky lg:top-[120px] lg:col-span-5 lg:max-h-[calc(100vh-144px)] lg:self-start lg:overflow-y-auto lg:pr-1"
          data-testid="project-context-sidebar"
          aria-label="Project context"
        >
          <section className="paper-card flex flex-col overflow-hidden" aria-label="Original request with evidence">
            <EvidenceViewer
              result={result}
              activeKind={activeKind}
              activeId={activeId}
              scrollTarget={scrollTarget}
              onSelect={(kind, id) => {
                setActiveKind(kind);
                setActiveId(id);
                const req = [...confirmed, ...unclear].find((r) => r.id === id);
                if (req) setScrollTarget(req.evidence[0] ?? null);
                else if (kind === "contradiction") {
                  const c = contradictions.find((x) => x.id === id);
                  setScrollTarget(c?.evidence_a ?? null);
                } else {
                  setScrollTarget(null);
                }
                // Bring the matching card into view on the right when a highlight is clicked
                requestAnimationFrame(() => {
                  const el = document.getElementById(`req-${id}`) ?? document.getElementById(`con-${id}`);
                  el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
                });
              }}
            />
          </section>

          <ScopeOverview
            templateName={result.project.template_name || result.project.project_type_label}
            confirmedCount={confirmed.length}
            openQuestions={openQuestions}
            blockers={openBlockers}
            hasOpenClarification={hasOpenClarification}
            onReviewClarification={() => document.getElementById("decision-centre")?.scrollIntoView({ behavior: "smooth", block: "start" })}
            onOpenBrief={onOpenBrief}
          />

          {sourcesPanel}
        </aside>

        {/* Right: three separate classification sections */}
        <div className="space-y-6 lg:col-span-7">
          {/* Contradictions band (only when relevant) — the most urgent finding, shown first */}
          {contradictions.length > 0 && (
            <section id="contradictions-scope" aria-labelledby="sec-contradictions" className="scroll-mt-32 rounded-xl2 border border-brick-line bg-brick-soft/60 p-4 sm:p-5">
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <ShieldAlert className="h-[18px] w-[18px] text-brick" aria-hidden="true" />
                <h2 id="sec-contradictions" className="font-display text-[21px] text-ink">
                  Contradictions in the request
                </h2>
                <span className="ml-auto text-[12px] font-medium text-brick">{contradictions.length} found</span>
              </div>
              <div className="space-y-3">
                {contradictions.map((c) => {
                  const open = openContradictions.has(c.id) || activeId === c.id;
                  return (
                    <article
                      key={c.id}
                      id={`con-${c.id}`}
                      className={`rounded-xl border bg-paper-raised transition ${activeId === c.id ? "border-brick shadow-lift" : "border-brick-line/70"}`}
                    >
                      <button type="button" className="flex w-full items-start gap-3 px-4 py-3 text-left" onClick={() => selectContradiction(c)} aria-pressed={activeId === c.id}>
                        <PriorityChip priority={c.severity} className="mt-0.5" />
                        <span className="min-w-0 flex-1">
                          <span className="block text-[14px] font-semibold text-ink">{c.title}</span>
                          <span className="mt-0.5 block text-[13px] leading-relaxed text-ink-soft">{c.description}</span>
                        </span>
                        <span className="mt-0.5 shrink-0 text-[11px] text-ink-muted">
                          {c.detected_by === "rules" ? "Rule check" : c.detected_by === "semantic" ? "Semantic check" : "AI + verified"}
                        </span>
                      </button>
                      <div className="grid gap-2 px-4 pb-3 sm:grid-cols-2">
                        <QuoteBox label={c.source_a_label ? `Statement A · ${c.source_a_label}` : "Statement A"} text={c.quote_a} active={activeId === c.id} />
                        <QuoteBox label={c.source_b_label ? `Statement B · ${c.source_b_label}` : "Statement B"} text={c.quote_b} active={activeId === c.id} />
                      </div>
                      {open && (
                        <p className="border-t border-brick-line/60 px-4 py-2.5 text-[12px] leading-relaxed text-ink-soft">
                          Both statements were located in the source text. Until the client chooses one, any requirement built on either
                          statement stays out of confirmed scope. The Decision centre below contains a specific question for this conflict.
                        </p>
                      )}
                    </article>
                  );
                })}
              </div>
            </section>
          )}

          {/* 1. Confirmed scope */}
          <section id="confirmed-scope" aria-labelledby="sec-confirmed" className="scroll-mt-32">
            <SectionHeader
              id="sec-confirmed"
              title="Confirmed scope"
              meta={`${confirmed.length} requirement${confirmed.length === 1 ? "" : "s"} · explicitly stated and verified`}
            />
            {confirmed.length === 0 ? (
              <EmptyState title="Nothing can be confirmed yet">
                The request is either too vague or its statements conflict. Everything below needs a decision from the client before it becomes
                agreed scope.
              </EmptyState>
            ) : (
              <div className="space-y-2.5">
                {confirmed.map((r, i) => (
                  <RequirementCard
                    key={r.id}
                    requirement={r}
                    variant="confirmed"
                    index={i}
                    active={activeId === r.id}
                    onSelect={() => selectRequirement(r, "confirmed")}
                    relatedDecisions={missingByRequirement.get(r.id) ?? []}
                    onFocusEvidence={(span) => {
                      setActiveId(r.id);
                      setActiveKind("confirmed");
                      setScrollTarget(span);
                    }}
                  />
                ))}
              </div>
            )}
          </section>

          {/* 2. Needs clarification */}
          <section id="unclear-scope" aria-labelledby="sec-unclear" className="scroll-mt-32">
            <SectionHeader
              id="sec-unclear"
              title="Needs clarification"
              meta={`${unclear.length} item${unclear.length === 1 ? "" : "s"} · not agreed scope until resolved`}
            />
            {unclear.length === 0 ? (
              <EmptyState title="No unclear items">Every requirement the AI proposed passed the evidence, interpretation and clarity checks.</EmptyState>
            ) : (
              <div className="space-y-2.5">
                {unclear.map((r, i) => (
                  <RequirementCard
                    key={r.id}
                    requirement={r}
                    variant="unclear"
                    index={i}
                    active={activeId === r.id}
                    onSelect={() => selectRequirement(r, "unclear")}
                    relatedDecisions={missingByRequirement.get(r.id) ?? []}
                    onFocusEvidence={(span) => {
                      setActiveId(r.id);
                      setActiveKind("unclear");
                      setScrollTarget(span);
                    }}
                  />
                ))}
              </div>
            )}
          </section>

          {/* 3. Missing decisions */}
          <section id="missing-scope" aria-labelledby="sec-missing" className="scroll-mt-32">
            <SectionHeader
              id="sec-missing"
              title="Missing decisions"
              meta={`${missing.length} decision${missing.length === 1 ? "" : "s"} the ${result.project.template_name || "project"} brief still needs`}
            />
            {missing.length === 0 ? (
              <EmptyState title="No standard decisions are missing">The request covers every decision the template expects for this project type.</EmptyState>
            ) : (
              <div className="space-y-2.5">
                {missing.map((m) => {
                  const active = activeId === m.id;
                  return (
                    <article
                      key={m.id}
                      id={`missing-${m.id}`}
                      className={`rounded-xl border bg-paper-raised transition ${active ? "border-amber shadow-lift" : "border-line hover:border-line-strong"}`}
                    >
                      <button type="button" className="flex w-full items-start gap-3 px-4 py-3 text-left" onClick={() => selectMissing(m)} aria-pressed={active}>
                        <PriorityChip priority={m.priority} className="mt-0.5" />
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                            <span className="font-mono text-[11px] text-ink-faint">{m.id}</span>
                            <span className="text-[14.5px] font-semibold text-ink">{m.title}</span>
                            <Pill tone="neutral">{CATEGORY_LABEL[m.category] ?? m.category}</Pill>
                          </span>
                          <span className="mt-1 block text-[13.5px] leading-relaxed text-ink-soft">{m.description}</span>
                          <span className="mt-1.5 block text-[13px] leading-relaxed text-ink-muted">
                            <span className="font-medium text-ink-soft">Why it matters: </span>
                            {m.why_it_matters}
                          </span>
                        </span>
                      </button>
                      <div className="px-4 pb-3 pl-[60px]">
                        <p className="text-[12.5px] leading-relaxed text-ink-muted">
                          <span className="font-medium text-ink-soft">Question for the client: </span>
                          {m.suggested_question}
                        </p>
                        {m.source === "validation" && (
                          <p className="mt-1 text-[11.5px] text-ink-muted">Detected by deterministic validation — the request never mentions this.</p>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      </div>

      {/* Decision centre */}
      <DecisionCentre
        result={result}
        onSelect={selectRequirement}
        highlightMissing={activeId}
        projectQuestions={projectQuestions}
        selectedQuestionIds={selectedQuestionIds}
        onToggleQuestion={onToggleQuestion}
        sharePanel={sharePanel}
      />

      {/* Footer actions */}
      <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
        <p className="max-w-xl text-[12.5px] leading-relaxed text-ink-muted">
          Reviewed the analysis? Open the brief editor to adjust the wording, tick deliverables and copy a clean version for your client.
        </p>
        <div className="flex gap-2">
          <button type="button" className="btn-ghost" onClick={onNewRequest}>
            Analyse another request
          </button>
          <button type="button" className="btn-primary" onClick={onOpenBrief}>
            Open brief editor <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ subcomponents */

function ScopeOverview({
  templateName,
  confirmedCount,
  openQuestions,
  blockers,
  hasOpenClarification,
  onReviewClarification,
  onOpenBrief,
}: {
  templateName: string;
  confirmedCount: number;
  openQuestions: number;
  blockers: number;
  hasOpenClarification: boolean;
  onReviewClarification: () => void;
  onOpenBrief: () => void;
}) {
  return (
    <section className="paper-card px-4 py-3.5" aria-labelledby="sec-scope-overview" data-testid="scope-overview">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="sec-scope-overview" className="eyebrow !mb-0">
          Scope overview
        </h2>
        {templateName && <span className="text-[11.5px] text-ink-muted">{templateName}</span>}
      </div>
      <dl className="mt-3 grid grid-cols-3 gap-px overflow-hidden rounded-lg border border-line bg-line">
        <div className="bg-paper-raised px-2.5 py-2" data-testid="scope-confirmed-count">
          <dt className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-ink-muted">Confirmed</dt>
          <dd className={`mt-0.5 text-[17px] font-semibold leading-none tabular-nums ${confirmedCount > 0 ? "text-teal-deep" : "text-ink-muted"}`}>
            {confirmedCount}
          </dd>
        </div>
        <div className="bg-paper-raised px-2.5 py-2" data-testid="scope-open-questions-count">
          <dt className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-ink-muted">Open questions</dt>
          <dd className={`mt-0.5 text-[17px] font-semibold leading-none tabular-nums ${openQuestions > 0 ? "text-amber" : "text-ink-muted"}`}>
            {openQuestions}
          </dd>
        </div>
        <div className="bg-paper-raised px-2.5 py-2" data-testid="scope-blockers-count">
          <dt className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-ink-muted">Blockers</dt>
          <dd className={`mt-0.5 text-[17px] font-semibold leading-none tabular-nums ${blockers > 0 ? "text-brick" : "text-ink-muted"}`}>
            {blockers}
          </dd>
        </div>
      </dl>
      <button
        type="button"
        onClick={hasOpenClarification ? onReviewClarification : onOpenBrief}
        data-testid="context-next-action"
        className="btn-primary btn-sm mt-3 w-full justify-between"
      >
        <span>{hasOpenClarification ? "Review client clarification questions" : "Open brief editor"}</span>
        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </section>
  );
}

function SectionNav({
  items,
  onOpenBrief,
}: {
  items: Array<{ id: string; label: string; target: string }>;
  onOpenBrief: () => void;
}) {
  const [active, setActive] = useState(items[0]?.target ?? "overview");
  const key = items.map((i) => i.target).join("|");

  useEffect(() => {
    const targets = key.split("|").filter(Boolean);
    const onScroll = () => {
      const offset = 132;
      let current = targets[0] ?? "";
      let best = -Infinity;
      for (const target of targets) {
        const el = document.getElementById(target);
        if (!el) continue;
        const top = el.getBoundingClientRect().top;
        if (top - offset <= 0 && top > best) {
          best = top;
          current = target;
        }
      }
      const doc = document.documentElement;
      if (targets.length > 0 && window.innerHeight + window.scrollY >= doc.scrollHeight - 8) {
        const last = targets[targets.length - 1];
        if (document.getElementById(last)) current = last;
      }
      setActive((prev) => (prev === current ? prev : current));
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, [key]);

  return (
    <nav
      aria-label="Analysis sections"
      data-testid="section-nav"
      className="sticky top-[64px] z-20 mb-5 rounded-xl border border-line bg-paper/95 px-2 py-1.5 shadow-sheet backdrop-blur-sm"
    >
      <div className="flex items-center gap-1.5">
        <div className="thin-scroll flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto">
          <span className="hidden shrink-0 pl-1.5 pr-2 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-ink-muted xl:inline">
            On this page
          </span>
          {items.map((item) => {
            const isActive = active === item.target;
            return (
              <a
                key={item.id}
                href={`#${item.target}`}
                onClick={() => setActive(item.target)}
                aria-current={isActive ? "location" : undefined}
                data-testid={`section-nav-${item.id}`}
                className={`inline-flex h-7 shrink-0 items-center rounded-lg px-2.5 text-[12px] font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-teal ${
                  isActive ? "bg-ink text-paper" : "text-ink-soft hover:bg-paper-sunk hover:text-ink"
                }`}
              >
                {item.label}
              </a>
            );
          })}
        </div>
        <span className="h-4 w-px shrink-0 bg-line" aria-hidden="true" />
        <button
          type="button"
          onClick={onOpenBrief}
          data-testid="section-nav-brief"
          className="inline-flex h-7 shrink-0 items-center gap-1 rounded-lg px-2 text-[12px] font-semibold text-teal-deep transition hover:bg-teal-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-teal sm:px-2.5"
        >
          Final Brief <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </nav>
  );
}

function Fact({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone: "normal" | "good" | "missing" | "alert" }) {
  const toneCls = {
    normal: "text-ink",
    good: "text-teal-deep",
    missing: "text-amber",
    alert: "text-brick",
  }[tone];
  return (
    <div className="min-w-0 bg-paper-raised px-4 py-3">
      <dt className="eyebrow">{label}</dt>
      <dd className={`mt-1 text-[15.5px] font-medium leading-snug ${toneCls}`}>{value}</dd>
      {sub && <dd className="mt-1 line-clamp-2 text-[12px] leading-snug text-ink-muted">“{sub.length > 110 ? sub.slice(0, 107) + "…" : sub}”</dd>}
    </div>
  );
}

function QuoteBox({ label, text, active }: { label: string; text: string; active: boolean }) {
  return (
    <div className={`rounded-lg border px-3 py-2 text-[13px] leading-relaxed ${active ? "border-brick/60 bg-brick-soft/70 text-ink" : "border-line bg-paper text-ink-soft"}`}>
      <div className="eyebrow mb-0.5 !text-[10px]">{label}</div>
      <span className="text-ink">“{text}”</span>
    </div>
  );
}

interface DecisionProps {
  result: AnalysisResponseV3;
  onSelect: (r: RequirementV3, kind: "confirmed" | "unclear") => void;
  highlightMissing: string | null;
  projectQuestions?: ProjectQuestion[];
  selectedQuestionIds?: Set<string>;
  onToggleQuestion?: (id: string) => void;
  sharePanel?: React.ReactNode;
}

const QUESTION_STATUS_LABEL: Record<string, string> = {
  pending: "Not shared",
  shared: "Shared — awaiting client",
  answered: "Answered — revalidating",
  under_review: "Under review",
  resolved: "Resolved",
  needs_further_clarification: "Needs further clarification",
  withdrawn: "Withdrawn",
  superseded: "Superseded by a later round",
};

const QUESTION_STATUS_TONE: Record<string, "teal" | "amber" | "brick" | "slate" | "neutral"> = {
  pending: "neutral",
  shared: "slate",
  answered: "amber",
  under_review: "amber",
  resolved: "teal",
  needs_further_clarification: "brick",
  withdrawn: "neutral",
  superseded: "neutral",
};

const PRIORITY_ORDER: Array<"blocker" | "high" | "medium"> = ["blocker", "high", "medium"];
const PRIORITY_GROUP_LABEL: Record<string, string> = { blocker: "Blockers — must be answered first", high: "High priority", medium: "Medium priority" };
const PRIORITY_GROUP_TONE: Record<string, string> = { blocker: "text-brick", high: "text-amber", medium: "text-ink-muted" };

const DecisionCentre = (() => {
  return function DecisionCentreInner({ result, onSelect, highlightMissing, projectQuestions, selectedQuestionIds, onToggleQuestion, sharePanel }: DecisionProps) {
    const questions = result.questions;
    const { copied, failed, copy } = useCopy();
    const statusByKey = new Map<string, ProjectQuestion>();
    for (const pq of projectQuestions || []) statusByKey.set(pq.question_key, pq);
    const selectable = Boolean(onToggleQuestion && selectedQuestionIds);
    const grouped = useMemo(
      () => ({
        blocker: questions.filter((q) => q.priority === "blocker"),
        high: questions.filter((q) => q.priority === "high"),
        medium: questions.filter((q) => q.priority === "medium"),
      }),
      [questions],
    );
    const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
    const toggleGroup = (p: string) =>
      setCollapsed((prev) => {
        const next = new Set(prev);
        if (next.has(p)) next.delete(p);
        else next.add(p);
        return next;
      });

    const copyQuestions = () => {
      void copy(formatQuestionsForCopy(questions, result.project.title));
    };

    const reqById = (id: string) => [...result.confirmed_requirements, ...result.unclear_requirements].find((r) => r.id === id);
    const questionKeyFor = (q: ClarificationQuestion): string => {
      // The project's question rows are matched by normalised text (the backend key is a hash).
      const norm = q.question.trim().replace(/\s+/g, " ").toLowerCase();
      for (const pq of projectQuestions || []) {
        if (pq.question.trim().replace(/\s+/g, " ").toLowerCase() === norm) return pq.id;
      }
      return "";
    };
    const isSelected = (q: ClarificationQuestion) => {
      const id = questionKeyFor(q);
      return Boolean(id && selectedQuestionIds?.has(id));
    };
    const selectAllIn = (p: "blocker" | "high" | "medium", next: boolean) => {
      if (!onToggleQuestion) return;
      for (const q of grouped[p]) {
        const id = questionKeyFor(q);
        if (!id) continue;
        const currently = selectedQuestionIds?.has(id) ?? false;
        if (currently !== next) onToggleQuestion(id);
      }
    };

    return (
      <section id="decision-centre" className="mt-10 scroll-mt-32" aria-labelledby="sec-decisions">
        <div className="paper-card overflow-hidden">
          <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
            <div className="min-w-0">
              <div className="eyebrow mb-1">Decision centre</div>
              <h2 id="sec-decisions" className="font-display text-[26px] leading-tight text-ink">
                Questions to ask before you quote
              </h2>
              <p className="mt-1 max-w-2xl text-[13.5px] leading-relaxed text-ink-soft">
                Ranked by what blocks the scope. Each question is tied to a specific ambiguity, contradiction or missing decision — not a
                generic request for “more details”.
                {selectable && " Tick the questions you want the client to answer, then generate a secure client clarification link below."}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <div className="hidden items-center gap-2 text-[11.5px] text-ink-muted sm:flex">
                {grouped.blocker.length > 0 && <span className="font-medium text-brick">{grouped.blocker.length} blocker</span>}
                {grouped.high.length > 0 && <span className="text-amber">{grouped.high.length} high</span>}
                {grouped.medium.length > 0 && <span>{grouped.medium.length} medium</span>}
              </div>
              <button type="button" className="btn-ghost btn-sm" onClick={copyQuestions} disabled={questions.length === 0} data-testid="copy-questions">
                {copied ? <Check className="h-4 w-4 text-teal" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
                {copied ? "Copied questions" : "Copy questions"}
              </button>
            </div>
          </div>

          {failed && (
            <p className="border-b border-brick-line bg-brick-soft px-6 py-2 text-[12.5px] text-brick">
              Your browser blocked clipboard access. Select the text of a question below and copy it manually.
            </p>
          )}

          {sharePanel}

          {questions.length === 0 ? (
            sharePanel ? null : (
              <div className="px-6 py-8">
                <MessageCircleQuestion className="mb-2 h-5 w-5 text-teal" aria-hidden="true" />
                <p className="text-[14px] font-medium text-ink">No blocking questions</p>
                <p className="mt-1 text-[13px] text-ink-muted">
                  The request was specific enough that no clarification questions were generated. You can still edit the brief to add your own
                  notes.
                </p>
              </div>
            )
          ) : (
            <ol className="divide-y divide-line">
              {PRIORITY_ORDER.flatMap((priority) => {
                const items = grouped[priority];
                if (items.length === 0) return [];
                const isCollapsed = collapsed.has(priority);
                const allSelected = items.length > 0 && items.every(isSelected);
                return [
                  <li key={`group-${priority}`} role="presentation" className="bg-paper px-5 py-2 sm:px-6">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => toggleGroup(priority)}
                        aria-expanded={!isCollapsed}
                        className="-my-1 flex min-h-[28px] items-center gap-1.5 py-1 text-[11px] font-semibold uppercase tracking-[0.1em]"
                      >
                        <ChevronDown className={`h-3.5 w-3.5 transition-transform ${isCollapsed ? "-rotate-90" : ""} ${PRIORITY_GROUP_TONE[priority]}`} aria-hidden="true" />
                        <span className={PRIORITY_GROUP_TONE[priority]}>{PRIORITY_GROUP_LABEL[priority]}</span>
                        <span className="font-mono text-[11px] font-normal text-ink-faint">{items.length}</span>
                      </button>
                      {selectable && (
                        <button type="button" className="btn-quiet" onClick={() => selectAllIn(priority, !allSelected)}>
                          {allSelected ? "Clear" : "Select all"}
                        </button>
                      )}
                    </div>
                  </li>,
                  ...items.map((q) => {
                    const idx = questions.indexOf(q);
                    const linkedReqs = q.related_requirement_ids.map(reqById).filter(Boolean) as RequirementV3[];
                    const isLinkedMissing = highlightMissing && (q.related_decision_id === highlightMissing || q.id === highlightMissing);
                    const key = questionKeyFor(q);
                    const pq = statusByKey.get(key);
                    const selected = isSelected(q);
                    return (
                      <li
                        key={q.id}
                        className={`px-5 py-4 transition sm:px-6 ${isLinkedMissing ? "bg-amber-soft/40" : selected ? "bg-teal-soft/30 shadow-[inset_3px_0_0_#0E6F66]" : ""} ${isCollapsed ? "hidden" : ""}`}
                        data-testid={`question-${q.id}`}
                        data-selected={selected ? "true" : "false"}
                      >
                        <div className="flex items-start gap-3">
                          {selectable ? (
                            <label
                              className="-m-1.5 flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-md transition hover:bg-teal-soft/50"
                              title="Include this question in the client clarification link"
                            >
                              <input
                                type="checkbox"
                                className="h-4 w-4 cursor-pointer accent-teal"
                                aria-label={`Select question ${idx + 1} for the client`}
                                checked={selectedQuestionIds!.has(key)}
                                disabled={!key}
                                onChange={() => {
                                  if (key) onToggleQuestion!(key);
                                }}
                                data-testid={`select-question-${q.id}`}
                              />
                            </label>
                          ) : (
                            <span className="mt-0.5 w-6 shrink-0 font-mono text-[12px] text-ink-faint">{String(idx + 1).padStart(2, "0")}</span>
                          )}
                          <div className="min-w-0 flex-1">
                            <div className="mb-1 flex flex-wrap items-center gap-2">
                              <PriorityChip priority={q.priority} />
                              {selected && (
                                <Pill tone="teal" data-testid={`selected-indicator-${q.id}`}>
                                  <Check className="h-3 w-3" aria-hidden="true" /> Selected for client
                                </Pill>
                              )}
                              <span className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink-muted">{QUESTION_KIND_LABEL[q.kind]}</span>
                              {pq && (
                                <Pill tone={QUESTION_STATUS_TONE[pq.status] ?? "neutral"} data-testid={`question-status-${q.id}`}>
                                  {QUESTION_STATUS_LABEL[pq.status] ?? pq.status}
                                  {pq.round_number ? ` · Round ${pq.round_number}` : ""}
                                </Pill>
                              )}
                            </div>
                            <p className="text-[15px] font-medium leading-snug text-ink">{q.question}</p>
                            <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-muted">
                              <span className="font-medium text-ink-soft">Why it matters: </span>
                              {q.why_it_matters}
                            </p>
                            {(linkedReqs.length > 0 || q.source_quotes.length > 0) && (
                              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                                {linkedReqs.map((r) => (
                                  <button
                                    key={r.id}
                                    type="button"
                                    className="rounded-md border border-line bg-paper px-2 py-0.5 text-[11.5px] font-medium text-ink-soft transition hover:border-teal hover:text-teal-deep"
                                    onClick={() => onSelect(r, r.final_classification === "confirmed" ? "confirmed" : "unclear")}
                                  >
                                    {r.id} · {r.title}
                                  </button>
                                ))}
                                {q.source_quotes.slice(0, 1).map((sq, i) => (
                                  <span key={i} className="max-w-full truncate rounded-md bg-paper-sunk px-2 py-0.5 text-[11.5px] italic text-ink-muted" title={sq}>
                                    “{sq.length > 90 ? sq.slice(0, 87) + "…" : sq}”
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>
                      </li>
                    );
                  }),
                ];
              })}
            </ol>
          )}

          {/* Optional recommendations — explicitly outside scope */}
          {result.recommendations.length > 0 && (
            <div className="border-t border-line bg-paper px-5 py-4 sm:px-6">
              <div className="mb-2 flex items-center gap-2">
                <ListChecks className="h-4 w-4 text-ink-muted" aria-hidden="true" />
                <h3 className="text-[13px] font-semibold text-ink">Optional recommendations — not included in scope</h3>
              </div>
              <ul className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
                {result.recommendations.map((rec) => (
                  <li key={rec.id} className="text-[12.5px] leading-relaxed text-ink-soft">
                    <span className="font-medium text-ink">{rec.title}</span> — {rec.description} <span className="text-ink-muted">{rec.rationale}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-[11.5px] text-ink-faint">
                <TriangleAlert className="mr-1 inline h-3 w-3" aria-hidden="true" />
                These come from the {result.project.template_name || "project"} template. They are suggestions only and are never added to confirmed deliverables.
              </p>
            </div>
          )}
        </div>
      </section>
    );
  };
})();

export { DecisionCentre };
