import { Compass, Plus } from "lucide-react";

interface Props {
  onHome: () => void;
  onNewAnalysis?: () => void;
  showNew?: boolean;
}

export function AppHeader({ onHome, onNewAnalysis, showNew }: Props) {
  return (
    <header className="sticky top-0 z-30 border-b border-line/80 bg-paper/90 backdrop-blur-sm">
      <div className="mx-auto flex h-14 max-w-page items-center justify-between gap-4 px-4 sm:px-6 lg:px-10">
        <button
          type="button"
          onClick={onHome}
          className="group flex items-center gap-2.5 rounded-md text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal"
          aria-label="BriefReady AI — home"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-md bg-ink text-paper transition group-hover:bg-teal-deep">
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" aria-hidden="true">
              <path d="M6 4h8a5 5 0 0 1 0 10h-4v6H6V4zm4 4v2h4a1 1 0 0 0 0-2h-4z" fill="currentColor" />
            </svg>
          </span>
          <span className="font-display text-[17px] font-medium tracking-tight text-ink">BriefReady AI</span>
        </button>

        <div className="flex items-center gap-2">
          <span className="hidden items-center gap-1.5 text-xs text-ink-muted md:inline-flex">
            <Compass className="h-3.5 w-3.5 text-teal" aria-hidden="true" />
            AI proposes. Code verifies.
          </span>
          {showNew && onNewAnalysis && (
            <button type="button" onClick={onNewAnalysis} className="btn-ghost btn-sm">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" /> New request
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
