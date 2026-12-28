/**
 * Client-link expiry display (Issue 5).
 *
 * The server's `expires_at` is authoritative (UTC ISO timestamp). The link's validity period
 * in whole days comes from the server (`validity_days`), or from the server's own
 * `created_at -> expires_at` interval. The viewer's clock is only used for the remaining
 * time, and the remaining-day count is capped at the issued validity period, so a 7-day
 * link can never display "8 days remaining".
 */

export interface ExpiryInfo {
  /** Exact local date and time the link stops working. */
  exact: string;
  /** Whole days the link was issued for, when known. */
  validityDays: number | null;
  /** True once the expiry time has passed. */
  expired: boolean;
  /** Brief human-readable remaining time, e.g. "6 days left" or "in 3 hours". */
  remaining: string;
}

function parseDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

function formatExact(d: Date): string {
  return d.toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function describeExpiry(
  expiresAt: string | null | undefined,
  opts: { createdAt?: string | null; serverTime?: string | null; validityDays?: number | null; now?: number } = {},
): ExpiryInfo | null {
  const expires = parseDate(expiresAt);
  if (!expires) return null;
  const now = opts.now ?? Date.now();
  let validityDays: number | null = null;
  if (typeof opts.validityDays === "number" && Number.isFinite(opts.validityDays) && opts.validityDays > 0) {
    validityDays = Math.round(opts.validityDays);
  } else {
    // Derive from the server's own timestamps (created_at -> expires_at), not the client clock.
    const created = parseDate(opts.createdAt);
    if (created) {
      const days = (expires.getTime() - created.getTime()) / 86400000;
      if (days >= 0.5) validityDays = Math.max(1, Math.round(days));
    }
  }
  const msLeft = expires.getTime() - now;
  const expired = msLeft <= 0;
  let remaining = "expired";
  if (!expired) {
    const minutes = Math.floor(msLeft / 60000);
    const hours = Math.floor(minutes / 60);
    // Round to the nearest day (so a freshly issued 7-day link reads "7 days left", not 6),
    // and never exceed the link's issued validity period.
    let days = Math.round(msLeft / 86400000);
    if (validityDays !== null && days > validityDays) days = validityDays;
    if (days >= 1) remaining = `${days} day${days === 1 ? "" : "s"} left`;
    else if (hours >= 1) remaining = `${hours} hour${hours === 1 ? "" : "s"} left`;
    else remaining = `${Math.max(1, minutes)} minute${minutes === 1 ? "" : "s"} left`;
  }
  return { exact: formatExact(expires), validityDays, expired, remaining };
}

/** "expires 5 Jan 2026, 6:00 pm (7-day link · 7 days left)" — exact time plus human duration. */
export function expiryLabel(
  expiresAt: string | null | undefined,
  opts: { createdAt?: string | null; serverTime?: string | null; validityDays?: number | null; now?: number } = {},
): string {
  const info = describeExpiry(expiresAt, opts);
  if (!info) return "expiry unknown";
  if (info.expired) return `expired on ${info.exact}`;
  const parts: string[] = [];
  if (info.validityDays) parts.push(`${info.validityDays}-day link`);
  parts.push(info.remaining);
  return `expires ${info.exact} (${parts.join(" · ")})`;
}
