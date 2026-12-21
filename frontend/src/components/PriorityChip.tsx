import type { Priority } from "../types/analysis";
import { PRIORITY_LABEL } from "../utils/format";

const styles: Record<Priority, string> = {
  blocker: "bg-brick-soft text-brick border-brick-line",
  high: "bg-amber-soft text-amber border-amber-line",
  medium: "bg-slateblue-soft text-slateblue border-slateblue/20",
};

export function PriorityChip({ priority, className = "" }: { priority: Priority; className?: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded border px-1.5 py-0.5 text-[10.5px] font-semibold uppercase tracking-[0.08em] ${styles[priority]} ${className}`}
    >
      {PRIORITY_LABEL[priority]}
    </span>
  );
}
