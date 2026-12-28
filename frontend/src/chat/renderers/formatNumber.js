/**
 * US number formatting for table cells. The raw value is never changed: callers put it in the cell's
 * `title`, so hovering shows the unformatted number.
 *
 * What a number means is guessed from the column name (the reply contract carries no types):
 *   money    "amount, upb, balance, aum, volume, price, loss ..."  -> $1,534,252,174.42
 *   percent  "rate, yield, wac, ltv ..."                           -> 10.13% (a value up to 1 is a fraction, x100)
 *   plain    ids, zip codes, years, phone ...                      -> untouched
 *   other numbers                                                  -> 1,234.5
 * A column the guess gets wrong still shows the raw value on hover.
 */

const MONEY = new Set([
  'amount', 'amt', 'upb', 'balance', 'aum', 'volume', 'price', 'value', 'cost', 'loss', 'collected', 'principal',
  'cash', 'payoff', 'premium', 'payment', 'holdback', 'fee', 'fees', 'revenue', 'basis', 'proceeds', 'draw',
]);
const PERCENT = new Set(['rate', 'yield', 'wac', 'coupon', 'ratio', 'pct', 'percent', 'ltv', 'ltc', 'arltv', 'share']);
const PLAIN = new Set(['id', 'number', 'num', 'zip', 'postal', 'year', 'phone', 'code', 'fico']);

/** @returns {'money'|'percent'|'plain'|'number'} */
export function columnKind(name) {
  const tokens = String(name).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  if (tokens.some((t) => PLAIN.has(t))) return 'plain';
  if (tokens.some((t) => PERCENT.has(t))) return 'percent';
  if (tokens.some((t) => MONEY.has(t))) return 'money';
  return 'number';
}

const fmt = (min, max, extra = {}) =>
  new Intl.NumberFormat('en-US', { minimumFractionDigits: min, maximumFractionDigits: max, ...extra });

/**
 * Formatters for one column, given all its values (so a column of whole dollars shows no cents).
 * @returns {null | ((v: number) => string)} null = leave the column as it is
 */
export function columnFormatter(name, values) {
  const nums = values.filter((v) => typeof v === 'number' && Number.isFinite(v));
  if (!nums.length) return null;
  const kind = columnKind(name);
  if (kind === 'plain') return null;
  const whole = nums.every(Number.isInteger);
  if (kind === 'money') {
    const f = whole ? fmt(0, 0, { style: 'currency', currency: 'USD' }) : fmt(2, 2, { style: 'currency', currency: 'USD' });
    return (v) => f.format(v);
  }
  if (kind === 'percent') {
    const fraction = nums.every((v) => Math.abs(v) <= 1);
    const f = fmt(2, 2);
    return (v) => `${f.format(fraction ? v * 100 : v)}%`;
  }
  const f = fmt(0, 2);
  return (v) => f.format(v);
}
