/**
 * Shared HireSense timezone utilities.
 * Backend stores timestamps in UTC and returns UTC ISO strings.
 * All UI timestamps convert explicitly into the user's browser local timezone.
 */

export function parseUtcDate(value) {
  if (!value) return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;

  const raw = String(value).trim();
  if (!raw) return null;

  // Treat ISO timestamps lacking an explicit offset (e.g. "2026-12-16T19:08:26") as UTC
  const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw);
  const normalized = /^\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}/.test(raw) && !hasOffset
    ? `${raw.replace(' ', 'T')}Z`
    : raw;

  const parsed = new Date(normalized);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function getLocalTimezoneLabel() {
  try {
    const parts = new Intl.DateTimeFormat('en-GB', { timeZoneName: 'short' }).formatToParts(new Date());
    const tzPart = parts.find((p) => p.type === 'timeZoneName')?.value;
    if (tzPart) return tzPart;
  } catch {
    // Fallback below
  }
  const offsetMin = -new Date().getTimezoneOffset();
  const sign = offsetMin >= 0 ? '+' : '-';
  const abs = Math.abs(offsetMin);
  return `UTC${sign}${String(Math.floor(abs / 60)).padStart(2, '0')}:${String(abs % 60).padStart(2, '0')}`;
}

export function formatLocalDateTime(value, { includeTz = true, fallback = '—' } = {}) {
  const date = parseUtcDate(value);
  if (!date) return fallback;

  const formatted = date.toLocaleString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  return includeTz ? `${formatted} ${getLocalTimezoneLabel()}` : formatted;
}

export function formatLocalDate(value, { fallback = '—' } = {}) {
  const date = parseUtcDate(value);
  if (!date) return fallback;

  return date.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

/**
 * Convert a local YYYY-MM-DD calendar picker string into exact UTC ISO start boundary.
 */
export function localDateStartToUtcIso(yyyyMmDd) {
  if (!yyyyMmDd) return null;
  const [y, m, d] = yyyyMmDd.split('-').map(Number);
  if (!y || !m || !d) return null;
  return new Date(y, m - 1, d, 0, 0, 0, 0).toISOString();
}

/**
 * Convert a local YYYY-MM-DD calendar picker string into exact UTC ISO end boundary.
 */
export function localDateEndToUtcIso(yyyyMmDd) {
  if (!yyyyMmDd) return null;
  const [y, m, d] = yyyyMmDd.split('-').map(Number);
  if (!y || !m || !d) return null;
  return new Date(y, m - 1, d, 23, 59, 59, 999).toISOString();
}
