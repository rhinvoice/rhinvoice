/** Mirrors rhinvoice.domain.numbering.sequence.validate_pattern for instant feedback. */
export type PatternProblem = "length" | "placeholder" | "counter" | "characters" | "year";

/** The fiscal year and the year after it (ADR 0047). */
export const YEAR_PLACEHOLDERS: readonly string[] = ["YYYY", "YY", "YYYY+1", "YY+1"];
const DATE_PLACEHOLDERS: readonly string[] = [...YEAR_PLACEHOLDERS, "MM", "DD"];

const PLACEHOLDER = /\{([A-Z]+(?:\+1)?)\}/g;

export function patternProblem(pattern: string, yearlyReset: boolean): PatternProblem | null {
  if (pattern === "" || pattern.length > 40) return "length";
  const names = [...pattern.matchAll(PLACEHOLDER)].map((match) => String(match[1]));
  const isCounter = (name: string) => /^N+$/.test(name);
  if (names.some((name) => !DATE_PLACEHOLDERS.includes(name) && !isCounter(name))) {
    return "placeholder";
  }
  if (names.filter(isCounter).length !== 1) return "counter";
  const literals = pattern.split(/\{[A-Z]+(?:\+1)?\}/);
  if (!literals.every((literal) => /^[A-Za-z0-9\-_/.]*$/.test(literal))) return "characters";
  if (yearlyReset && !names.some((name) => YEAR_PLACEHOLDERS.includes(name))) return "year";
  return null;
}
