import { ArrowRight, Lock, ShieldCheck, Sparkles, Wand2, FileText, ScanSearch, ListChecks } from "lucide-react";
import { useMemo, useState } from "react";
import { motion } from "framer-motion";
import { SAMPLE_REQUESTS } from "../utils/samples";
import { formatNumber } from "../utils/format";
import type { HealthResponse } from "../types/analysis";

interface Props {
  initialText: string;
  maxChars: number;
  health: HealthResponse | null;
  healthChecked: boolean;
  errorMessage: string | null;
  onSubmit: (text: string) => void;
}

const EXAMPLES = [
  "Bakery website with menu and orders",
  "E-commerce store with payments and shipping",
  "Mobile app for Android and iOS",
  "Portfolio website for a photographer",
  "AI chatbot for a clinic",
  "SaaS platform with subscriptions",
];

export function RequestWorkspace({ initialText, maxChars, health, healthChecked, errorMessage, onSubmit }: Props) {
  const [text, setText] = useState(initialText);
  const [touched, setTouched] = useState(false);

  const trimmed = text.trim();
  const chars = text.length;
  const overLimit = chars > maxChars;
  const tooShort = trimmed.length > 0 && trimmed.length < 20;
  const isEmpty = trimmed.length === 0;
  const canSubmit = !isEmpty && !overLimit && !tooShort;

  const localError = useMemo(() => {
    if (!touched) return null;
    if (isEmpty) return "Paste a client request first — the input is empty.";
    if (tooShort) return "That is too short to analyse. Add a sentence or two describing what the client wants.";
    if (overLimit) return `This request is ${formatNumber(chars - maxChars)} characters over the ${formatNumber(maxChars)} character limit. Shorten it or split it into two analyses.`;
    return null;
  }, [touched, isEmpty, tooShort, overLimit, chars, maxChars]);

  const submit = () => {
    setTouched(true);
    if (!canSubmit) return;
    onSubmit(text);
  };

  const loadSample = (sampleText: string) => {
    setText(sampleText);
    setTouched(false);
  };

  const counterTone = overLimit ? "text-brick" : chars > maxChars * 0.9 ? "text-amber" : "text-ink-muted";

  return (
    <div className="mx-auto max-w-page px-4 pb-20 pt-8 sm:px-6 lg:px-10">
      <div className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:gap-12">
        {/* Left: editorial intro */}
        <motion.div
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3 }}
          className="lg:col-span-5 lg:pt-4"
        >
          <p className="eyebrow mb-3">Requirement intelligence for software teams</p>
          <h1 className="font-display text-[38px] font-medium leading-[1.08] tracking-tight text-ink sm:text-[48px]">
            Build what clients <em className="not-italic text-teal">mean</em>,
            <br />
            not what developers <em className="not-italic text-amber">assume</em>.
          </h1>
          <p className="mt-5 max-w-md text-[15.5px] leading-relaxed text-ink-soft">
            Paste a vague client message. BriefReady separates what was actually said from what was guessed, checks every claim against
            the original words, and hands you the questions to ask before you quote.
          </p>

          <div className="mt-7 space-y-3.5">
            <Step n="01" icon={<ScanSearch className="h-4 w-4" aria-hidden="true" />} title="Extract with evidence">
              Requirements are proposed by AI with exact source quotes — never paraphrased.
            </Step>
            <Step n="02" icon={<ShieldCheck className="h-4 w-4" aria-hidden="true" />} title="Verify in Python">
              Every quote is located in your text; numbers, negations, vague words and conflicts are checked by deterministic rules.
            </Step>
            <Step n="03" icon={<ListChecks className="h-4 w-4" aria-hidden="true" />} title="Decide before you build">
              Confirmed scope, open questions ranked by blockers, missing decisions and a brief you can edit and send.
            </Step>
          </div>

          <div className="mt-8 flex flex-wrap gap-x-5 gap-y-2 text-[12px] text-ink-muted">
            <span className="inline-flex items-center gap-1.5">
              <Lock className="h-3.5 w-3.5" aria-hidden="true" /> No account needed
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Wand2 className="h-3.5 w-3.5" aria-hidden="true" /> Nothing is stored on our servers
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" /> AI proposes. Code verifies.
            </span>
          </div>
        </motion.div>

        {/* Right: request input */}
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, delay: 0.06 }}
          className="lg:col-span-7"
        >
          <div className="paper-card overflow-hidden">
            <div className="flex items-center justify-between border-b border-line px-5 py-3">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-ink-muted" aria-hidden="true" />
                <label htmlFor="client-request" className="text-[13px] font-semibold text-ink">
                  Client request
                </label>
              </div>
              <span className="text-[11.5px] text-ink-muted">Unstructured message, email or WhatsApp chat</span>
            </div>

            <textarea
              id="client-request"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (!touched) setTouched(true);
              }}
              onBlur={() => setTouched(true)}
              placeholder={"Paste the client's message here — exactly as they wrote it.\n\nFor example: “Hi, I need a website for my bakery with the menu and a contact form. Something modern. Budget around 50k, need it soon.”"}
              rows={13}
              spellCheck={false}
              aria-invalid={Boolean(localError)}
              aria-describedby="request-help request-counter"
              className={`block w-full resize-y border-0 bg-paper-raised px-5 py-4 font-sans text-[15.5px] leading-[1.75] text-ink placeholder:text-ink-faint focus:outline-none focus:ring-0 ${
                localError ? "ring-1 ring-inset ring-brick/50" : ""
              }`}
            />

            <div className="border-t border-line px-5 py-3">
              {(localError || errorMessage) && (
                <div role="alert" className="mb-3 rounded-lg border border-brick-line bg-brick-soft px-3 py-2 text-[12.5px] leading-relaxed text-brick">
                  {localError ?? errorMessage}
                </div>
              )}

              {tooShort && !localError && (
                <p className="mb-3 text-[12px] text-amber">Add a little more detail — at least 20 characters are needed.</p>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px]">
                  <span id="request-counter" className={`font-mono text-[11.5px] ${counterTone}`}>
                    {formatNumber(chars)} / {formatNumber(maxChars)} characters
                  </span>
                  <span id="request-help" className="text-ink-muted">
                    Emails, phone numbers and credentials are masked before the AI sees them.
                  </span>
                </div>
                <button type="button" className="btn-primary px-5" onClick={submit} data-testid="analyze-button">
                  Analyse request
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>

          {/* Sample requests */}
          <div className="mt-5">
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <span className="eyebrow">Try a sample request</span>
              <span className="text-[11.5px] text-ink-muted">Loads into the box above — analysis is always live</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {SAMPLE_REQUESTS.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => loadSample(s.text)}
                  title={s.hint}
                  className="group rounded-lg border border-line bg-paper-raised px-3 py-1.5 text-left text-[12.5px] text-ink-soft transition hover:border-teal hover:text-teal-deep"
                >
                  <span className="font-medium">{s.label}</span>
                  <span className="ml-1.5 text-[11px] text-ink-faint group-hover:text-teal/70">· {s.hint}</span>
                </button>
              ))}
            </div>
            <p className="mt-3 text-[11.5px] leading-relaxed text-ink-muted">
              Works with: {EXAMPLES.join(" · ")}.
            </p>
          </div>

          {/* Privacy + health notice */}
          <div className="mt-6 rounded-xl border border-line bg-paper-raised/70 px-4 py-3 text-[12px] leading-relaxed text-ink-muted">
            <p className="flex items-start gap-2">
              <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
              <span>
                <strong className="font-medium text-ink-soft">Privacy:</strong> BriefReady is stateless — your request is analysed in memory and
                never saved to a database. Common sensitive details are masked before the text is sent to Google Gemini. Editing drafts stay
                in your browser only.
              </span>
            </p>
            {healthChecked && health && !health.ai_configured && (
              <p className="mt-2 rounded-md border border-amber-line bg-amber-soft px-2.5 py-1.5 text-[12px] text-amber">
                The analysis service is running, but its AI key is not configured. An administrator needs to set GEMINI_API_KEY.
              </p>
            )}
            {healthChecked && !health && (
              <p className="mt-2 rounded-md border border-brick-line bg-brick-soft px-2.5 py-1.5 text-[12px] text-brick">
                The analysis service cannot be reached right now. You can still paste your request and try again shortly.
              </p>
            )}
          </div>
        </motion.div>
      </div>
    </div>
  );
}

function Step({ n, icon, title, children }: { n: string; icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3">
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-paper-raised text-teal">
        {icon}
      </div>
      <div>
        <p className="text-[13.5px] font-semibold text-ink">
          <span className="mr-1.5 font-mono text-[11px] font-normal text-ink-faint">{n}</span>
          {title}
        </p>
        <p className="mt-0.5 max-w-sm text-[12.5px] leading-relaxed text-ink-muted">{children}</p>
      </div>
    </div>
  );
}
