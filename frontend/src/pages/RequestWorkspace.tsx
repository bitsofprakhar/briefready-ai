import { ArrowRight, Lock, ShieldCheck, Sparkles, Wand2, FileText, ScanSearch, ListChecks, Paperclip, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import { SAMPLE_REQUESTS } from "../utils/samples";
import { formatNumber } from "../utils/format";
import type { HealthResponse } from "../types/analysis";

export interface UploadFileItem {
  file: File;
  transcript?: boolean;
}

interface Props {
  initialText: string;
  maxChars: number;
  health: HealthResponse | null;
  healthChecked: boolean;
  errorMessage: string | null;
  onSubmit: (text: string, uploads?: UploadFileItem[]) => void;
  /** Whether file uploads are offered (persistent project flow). */
  allowUploads?: boolean;
  busy?: boolean;
}

const ACCEPTED_TYPES = ".pdf,.docx,.png,.jpg,.jpeg,.webp,.txt,.md,.csv";
const MAX_FILES = 5;
const MAX_FILE_BYTES = 10 * 1024 * 1024;

function fileKind(name: string): "pdf" | "docx" | "image" | "text" | "other" {
  const lower = name.toLowerCase();
  if (lower.endsWith(".pdf")) return "pdf";
  if (lower.endsWith(".docx")) return "docx";
  if (/\.(png|jpe?g|webp)$/.test(lower)) return "image";
  if (/\.(txt|md|csv)$/.test(lower)) return "text";
  return "other";
}

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

const EXAMPLES = [
  "Bakery website with menu and orders",
  "E-commerce store with payments and shipping",
  "Mobile app for Android and iOS",
  "Portfolio website for a photographer",
  "AI chatbot for a clinic",
  "SaaS platform with subscriptions",
];

export function RequestWorkspace({ initialText, maxChars, health, healthChecked, errorMessage, onSubmit, allowUploads = false, busy = false }: Props) {
  const [text, setText] = useState(initialText);
  const [touched, setTouched] = useState(false);
  const [uploads, setUploads] = useState<UploadFileItem[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const trimmed = text.trim();
  const chars = text.length;
  const overLimit = chars > maxChars;
  const tooShort = trimmed.length > 0 && trimmed.length < 20;
  const isEmpty = trimmed.length === 0;
  const hasUploads = uploads.length > 0;
  const canSubmit = !overLimit && !tooShort && (!isEmpty || hasUploads) && !busy;

  const localError = useMemo(() => {
    if (!touched) return null;
    if (isEmpty && !hasUploads) return "Paste a client request first — the input is empty.";
    if (tooShort && !hasUploads) return "That is too short to analyse. Add a sentence or two describing what the client wants.";
    if (overLimit) return `This request is ${formatNumber(chars - maxChars)} characters over the ${formatNumber(maxChars)} character limit. Shorten it or split it into two analyses.`;
    return null;
  }, [touched, isEmpty, tooShort, overLimit, chars, maxChars, hasUploads]);

  const submit = () => {
    setTouched(true);
    if (!canSubmit) return;
    onSubmit(text, allowUploads && hasUploads ? uploads : undefined);
  };

  const loadSample = (sampleText: string) => {
    setText(sampleText);
    setTouched(false);
  };

  const addFiles = (files: FileList | File[]) => {
    setFileError(null);
    const incoming = Array.from(files);
    const next: UploadFileItem[] = [];
    const problems: string[] = [];
    for (const file of incoming) {
      const kind = fileKind(file.name);
      if (kind === "other") {
        problems.push(`${file.name}: unsupported file type. Use PDF, DOCX, PNG/JPG/WebP, TXT or Markdown.`);
        continue;
      }
      if (file.size > MAX_FILE_BYTES) {
        problems.push(`${file.name}: larger than the 10 MB upload limit.`);
        continue;
      }
      if (uploads.length + next.length >= MAX_FILES) {
        problems.push(`At most ${MAX_FILES} files can be added to one project.`);
        break;
      }
      next.push({ file });
    }
    if (next.length > 0) setUploads((prev) => [...prev, ...next]);
    if (problems.length > 0) setFileError(problems.join(" "));
  };

  const removeUpload = (index: number) => setUploads((prev) => prev.filter((_, i) => i !== index));
  const toggleTranscript = (index: number) =>
    setUploads((prev) => prev.map((u, i) => (i === index ? { ...u, transcript: !u.transcript } : u)));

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
              Confirmed scope, open questions ranked by blockers, missing decisions and a brief you can edit, share for client answers and send.
            </Step>
          </div>

          <div className="mt-8 flex flex-wrap gap-x-5 gap-y-2 text-[12px] text-ink-muted">
            <span className="inline-flex items-center gap-1.5">
              <Lock className="h-3.5 w-3.5" aria-hidden="true" /> No account needed
            </span>
            <span className="inline-flex items-center gap-1.5" data-testid="privacy-chip">
              <Wand2 className="h-3.5 w-3.5" aria-hidden="true" /> Saved to your private project · raw files never stored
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
                <button type="button" className="btn-primary px-5" onClick={submit} disabled={busy} data-testid="analyze-button">
                  {busy ? "Starting…" : "Analyse request"}
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>

          {/* Upload area (persistent projects) */}
          {allowUploads && (
            <div className="mt-5" data-testid="upload-area">
              <div className="mb-2.5 flex items-center justify-between gap-2">
                <span className="eyebrow">Add documents, screenshots or a transcript (optional)</span>
                <span className="text-[11.5px] text-ink-muted">PDF · DOCX · PNG/JPG · TXT/MD · up to 10 MB each</span>
              </div>
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  if (e.dataTransfer.files.length > 0) addFiles(e.dataTransfer.files);
                }}
                className={`rounded-xl border border-dashed px-4 py-4 transition ${dragOver ? "border-teal bg-teal-soft/50" : "border-line-strong bg-paper-raised/70"}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="flex items-start gap-2 text-[12.5px] leading-relaxed text-ink-soft">
                    <Paperclip className="mt-0.5 h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />
                    <span>
                      Drop files here or choose them. Each source is analysed with the same evidence verification, and every requirement
                      keeps its source (page, paragraph or speaker). Meeting transcripts can be uploaded as text with speaker labels.
                    </span>
                  </p>
                  <button type="button" className="btn-ghost" onClick={() => fileInputRef.current?.click()} data-testid="choose-files">
                    <Paperclip className="h-4 w-4" aria-hidden="true" /> Choose files
                  </button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    accept={ACCEPTED_TYPES}
                    className="hidden"
                    data-testid="file-input"
                    onChange={(e) => {
                      if (e.target.files) addFiles(e.target.files);
                      e.target.value = "";
                    }}
                  />
                </div>
                {fileError && (
                  <p role="alert" className="mt-2 rounded-md border border-brick-line bg-brick-soft px-2.5 py-1.5 text-[12px] text-brick">
                    {fileError}
                  </p>
                )}
                {uploads.length > 0 && (
                  <ul className="mt-3 space-y-1.5" data-testid="upload-list">
                    {uploads.map((u, i) => {
                      const kind = fileKind(u.file.name);
                      return (
                        <li key={`${u.file.name}-${i}`} className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-paper px-2.5 py-1.5 text-[12px]">
                          <span className="rounded bg-paper-sunk px-1.5 py-0.5 text-[10.5px] font-medium uppercase text-ink-muted">{kind}</span>
                          <span className="min-w-0 flex-1 truncate font-medium text-ink" title={u.file.name}>{u.file.name}</span>
                          <span className="text-ink-muted">{formatBytes(u.file.size)}</span>
                          {kind === "text" && (
                            <label className="inline-flex items-center gap-1 text-[11.5px] text-ink-soft">
                              <input type="checkbox" checked={Boolean(u.transcript)} onChange={() => toggleTranscript(i)} className="accent-teal" />
                              Meeting transcript
                            </label>
                          )}
                          <button type="button" className="btn-quiet text-brick" onClick={() => removeUpload(i)} aria-label={`Remove ${u.file.name}`}>
                            <X className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </div>
          )}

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
                <strong className="font-medium text-ink-soft">Privacy:</strong> Analyses are saved as projects in the BriefReady database so
                you can recover them after a refresh and share clarification links. Raw uploaded files are never stored — only the extracted text
                and source references. Common sensitive details are masked before text is sent to Google Gemini; uploaded images and scanned PDFs
                are sent to Gemini for text extraction (OCR). You can delete a project at any time.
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
