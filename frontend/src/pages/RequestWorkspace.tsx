import {
  ArrowRight,
  FileImage,
  FileText,
  FileUp,
  Lock,
  MessageSquareText,
  Paperclip,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { useMemo, useRef, useState } from "react";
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

type FileKind = "pdf" | "docx" | "image" | "text" | "other";

function fileKind(name: string): FileKind {
  const lower = name.toLowerCase();
  if (lower.endsWith(".pdf")) return "pdf";
  if (lower.endsWith(".docx")) return "docx";
  if (/\.(png|jpe?g|webp)$/.test(lower)) return "image";
  if (/\.(txt|md|csv)$/.test(lower)) return "text";
  return "other";
}

const KIND_META: Record<Exclude<FileKind, "other">, { label: string; hint: string; icon: React.ReactNode }> = {
  pdf: { label: "PDF", hint: "Pages are cited in evidence", icon: <FileText className="h-4 w-4" aria-hidden="true" /> },
  docx: { label: "Word", hint: "Paragraphs and tables", icon: <FileText className="h-4 w-4" aria-hidden="true" /> },
  image: { label: "Screenshot", hint: "Text read with OCR", icon: <FileImage className="h-4 w-4" aria-hidden="true" /> },
  text: { label: "Text / transcript", hint: "Speaker labels become turns", icon: <MessageSquareText className="h-4 w-4" aria-hidden="true" /> },
};

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export function RequestWorkspace({ initialText, maxChars, health, healthChecked, errorMessage, onSubmit, allowUploads = false, busy = false }: Props) {
  const [text, setText] = useState(initialText);
  const [touched, setTouched] = useState(false);
  const [attempted, setAttempted] = useState(false);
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
    // The empty-input error only appears after a real submission attempt — never on blur or
    // before the user submits. Sample clicks therefore cannot shift the layout mid-click.
    if (isEmpty && !hasUploads) return attempted ? "Paste a client request first — the input is empty." : null;
    if (tooShort && !hasUploads && (attempted || touched)) {
      return "That is too short to analyse. Add a sentence or two describing what the client wants.";
    }
    if (overLimit && (attempted || touched)) {
      return `This request is ${formatNumber(chars - maxChars)} characters over the ${formatNumber(maxChars)} character limit. Shorten it or split it into two analyses.`;
    }
    return null;
  }, [attempted, touched, isEmpty, tooShort, overLimit, chars, maxChars, hasUploads]);

  const submit = () => {
    setAttempted(true);
    setTouched(true);
    if (!canSubmit) return;
    onSubmit(text, allowUploads && hasUploads ? uploads : undefined);
  };

  const loadSample = (sampleText: string) => {
    setText(sampleText);
    setTouched(false);
    setAttempted(false);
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
    <div className="mx-auto max-w-page px-4 pb-16 pt-6 sm:px-6 sm:pt-10 lg:px-10">
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12 lg:gap-12">
        {/* Left: editorial intro. On mobile the input card comes first (order utilities below). */}
        <div className="order-2 lg:order-1 lg:col-span-5 lg:pt-3">
          <p className="eyebrow mb-3">Requirement intelligence for software teams</p>
          <h1 className="font-display text-[34px] font-medium leading-[1.08] tracking-tight text-ink sm:text-[44px] xl:text-[48px]">
            Build what clients <em className="not-italic text-teal">mean</em>,<br className="hidden sm:block" /> not what developers{" "}
            <em className="not-italic text-amber">assume</em>.
          </h1>
          <p className="mt-4 max-w-md text-[15px] leading-relaxed text-ink-soft">
            Paste a client message, upload their documents and screenshots, or add a call transcript. BriefReady separates what was
            actually said from what was guessed, verifies every claim against the source, and gives you the questions to ask before
            you quote.
          </p>

          <ol className="mt-7 space-y-4 border-l border-line pl-5">
            <IntroStep n="1" icon={<ScanSearch className="h-4 w-4" aria-hidden="true" />} title="Extract with evidence">
              Requirements are proposed by AI with exact source quotes — never paraphrased.
            </IntroStep>
            <IntroStep n="2" icon={<ShieldCheck className="h-4 w-4" aria-hidden="true" />} title="Verify in Python">
              Every quote is located in its source; numbers, negations, vague words, conflicts and meaning are checked.
            </IntroStep>
            <IntroStep n="3" icon={<Sparkles className="h-4 w-4" aria-hidden="true" />} title="Clarify with the client">
              Share a secure link. Client answers become new evidence and the brief regenerates itself.
            </IntroStep>
          </ol>

          <div className="mt-7 flex flex-wrap gap-x-5 gap-y-2 text-[12px] text-ink-muted">
            <span className="inline-flex items-center gap-1.5">
              <Lock className="h-3.5 w-3.5" aria-hidden="true" /> No account needed
            </span>
            <span className="inline-flex items-center gap-1.5" data-testid="privacy-chip">
              <ShieldCheck className="h-3.5 w-3.5 text-teal" aria-hidden="true" /> Saved to your private project · raw files never stored
            </span>
          </div>
        </div>

        {/* Right: request input */}
        <div className="order-1 lg:order-2 lg:col-span-7">
          <div className="paper-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-ink-muted" aria-hidden="true" />
                <label htmlFor="client-request" className="text-[13px] font-semibold text-ink">
                  Client request
                </label>
              </div>
              <span className="text-[11.5px] text-ink-muted">Message, email or WhatsApp chat</span>
            </div>

            <textarea
              id="client-request"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (!touched) setTouched(true);
              }}
              placeholder={"Paste the client's message here — exactly as they wrote it.\n\nFor example: “Hi, I need a website for my bakery with the menu and a contact form. Something modern. Budget around 50k, need it soon.”"}
              rows={10}
              spellCheck={false}
              aria-invalid={Boolean(localError)}
              aria-describedby="request-help request-counter"
              className={`block w-full resize-y border-0 bg-paper-raised px-5 py-4 font-sans text-[15.5px] leading-[1.75] text-ink placeholder:text-ink-faint focus:outline-none focus:ring-0 ${
                localError ? "ring-1 ring-inset ring-brick/50" : ""
              }`}
            />

            {/* Upload zone: one place for documents, screenshots and transcripts */}
            {allowUploads && (
              <div
                data-testid="upload-area"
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
                className={`border-t px-5 py-3 transition ${dragOver ? "bg-teal-soft/60 ring-1 ring-inset ring-teal/40" : "bg-paper"}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-ink">
                      <Paperclip className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" /> Add client documents or a transcript
                      <span className="font-normal text-ink-muted">(optional)</span>
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {(Object.keys(KIND_META) as Array<Exclude<FileKind, "other">>).map((k) => (
                        <span key={k} title={KIND_META[k].hint} className="inline-flex items-center gap-1 rounded-md border border-line bg-paper-raised px-1.5 py-0.5 text-[11px] text-ink-soft">
                          <span className="text-ink-muted">{KIND_META[k].icon}</span>
                          {KIND_META[k].label}
                        </span>
                      ))}
                    </div>
                  </div>
                  <button type="button" className="btn-ghost btn-sm" onClick={() => fileInputRef.current?.click()} data-testid="choose-files">
                    <FileUp className="h-4 w-4" aria-hidden="true" /> Choose files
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
                <p className="mt-2 text-[11.5px] leading-relaxed text-ink-muted">
                  Drop files here. Up to {MAX_FILES} files, 10 MB each. Every requirement keeps its source (page, paragraph, speaker or
                  screenshot). Text files with “Speaker:” lines are treated as meeting transcripts.
                </p>
                {fileError && (
                  <p role="alert" className="mt-2 rounded-md border border-brick-line bg-brick-soft px-2.5 py-1.5 text-[12px] text-brick">
                    {fileError}
                  </p>
                )}
                {uploads.length > 0 && (
                  <ul className="mt-3 space-y-1.5" data-testid="upload-list">
                    {uploads.map((u, i) => {
                      const kind = fileKind(u.file.name);
                      const meta = kind === "other" ? null : KIND_META[kind];
                      return (
                        <li key={`${u.file.name}-${i}`} className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-paper-raised px-2.5 py-2 text-[12.5px]">
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line bg-paper text-ink-muted">
                            {meta?.icon}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate font-medium text-ink" title={u.file.name}>{u.file.name}</span>
                            <span className="text-[11px] text-ink-muted">
                              {meta?.label ?? "File"} · {formatBytes(u.file.size)}
                              {u.transcript ? " · read as transcript" : ""}
                            </span>
                          </span>
                          {kind === "text" && (
                            <label className="inline-flex items-center gap-1.5 text-[11.5px] text-ink-soft">
                              <input type="checkbox" checked={Boolean(u.transcript)} onChange={() => toggleTranscript(i)} className="h-3.5 w-3.5 accent-teal" />
                              Meeting transcript
                            </label>
                          )}
                          <button type="button" className="btn-quiet text-ink-muted hover:text-brick" onClick={() => removeUpload(i)} aria-label={`Remove ${u.file.name}`}>
                            <X className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}

            <div className="border-t border-line bg-paper-raised px-5 py-3">
              {(localError || errorMessage) && (
                <div role="alert" className="mb-3 rounded-lg border border-brick-line bg-brick-soft px-3 py-2 text-[12.5px] leading-relaxed text-brick">
                  {localError ?? errorMessage}
                </div>
              )}
              {tooShort && !localError && <p className="mb-3 text-[12px] text-amber">Add a little more detail — at least 20 characters are needed.</p>}

              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-1 text-[12px]">
                  <span id="request-counter" className={`font-mono text-[11.5px] tabular-nums ${counterTone}`}>
                    {formatNumber(chars)} / {formatNumber(maxChars)}
                  </span>
                  <span id="request-help" className="text-ink-muted">
                    Emails, phone numbers and credentials are masked before the AI sees them.
                  </span>
                </div>
                <button
                  type="button"
                  className="btn-primary btn-lg w-full sm:w-auto"
                  onClick={submit}
                  disabled={busy}
                  data-testid="analyze-button"
                >
                  {busy ? "Starting…" : "Analyse request"}
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>

          {/* Sample requests */}
          <div className="mt-5">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="eyebrow">Or try a sample</span>
              <span className="hidden text-[11.5px] text-ink-muted sm:inline">Loads into the box above — analysis is always live</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {SAMPLE_REQUESTS.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => loadSample(s.text)}
                  title={s.hint}
                  data-testid={`sample-${s.id}`}
                  className="rounded-lg border border-line bg-paper-raised px-2.5 py-1.5 text-[12.5px] font-medium text-ink-soft transition hover:border-teal hover:bg-teal-soft/40 hover:text-teal-deep focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal"
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>

          {/* Privacy + health notice */}
          <div className="mt-5 rounded-xl border border-line bg-paper-raised/70 px-4 py-3 text-[12px] leading-relaxed text-ink-muted">
            <p className="flex items-start gap-2">
              <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
              <span>
                <strong className="font-medium text-ink-soft">Privacy:</strong> analyses are saved as projects so you can recover them after a
                refresh and share clarification links. Raw uploaded files are never stored — only the extracted text and source references.
                Sensitive details are masked before text is sent to Google Gemini; uploaded images and scanned PDFs are sent to Gemini for
                text extraction (OCR). You can delete a project at any time.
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
        </div>
      </div>
    </div>
  );
}

function IntroStep({ n, icon, title, children }: { n: string; icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <li className="relative flex items-start gap-3">
      <span className="absolute -left-[33px] flex h-[26px] w-[26px] items-center justify-center rounded-full border border-line bg-paper-raised text-teal">
        {icon}
      </span>
      <div className="pl-1">
        <p className="text-[13.5px] font-semibold text-ink">
          <span className="mr-1.5 font-mono text-[11px] font-normal text-ink-faint">0{n}</span>
          {title}
        </p>
        <p className="mt-0.5 max-w-sm text-[12.5px] leading-relaxed text-ink-muted">{children}</p>
      </div>
    </li>
  );
}
