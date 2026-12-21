import { useCallback, useEffect, useRef, useState } from "react";
import { copyText } from "../utils/format";

/** Copy helper with a short "copied" confirmation state. */
export function useCopy(resetMs = 2200) {
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, []);

  const copy = useCallback(
    async (text: string): Promise<boolean> => {
      const ok = await copyText(text);
      setCopied(ok);
      setFailed(!ok);
      if (timer.current) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => {
        setCopied(false);
        setFailed(false);
      }, resetMs);
      return ok;
    },
    [resetMs],
  );

  return { copied, failed, copy };
}
