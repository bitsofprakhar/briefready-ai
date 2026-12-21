import { useEffect, useState } from "react";
import { getHealth } from "../services/api";
import type { HealthResponse } from "../types/analysis";

/** Reads GET /api/health once so the UI can surface an honest backend status. */
export function useHealth() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    let alive = true;
    getHealth().then((h) => {
      if (!alive) return;
      setHealth(h);
      setChecked(true);
    });
    return () => {
      alive = false;
    };
  }, []);

  return { health, checked };
}
