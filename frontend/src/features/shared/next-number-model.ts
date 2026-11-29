import type { DocumentSequence, NextNumber } from "@/features/shared/next-number-api";
import type { T } from "@/lib/i18n";

const JANUARY = 1;

/**
 * The note before issuing the first document of a new (fiscal) year (ADR 0047), e.g.
 * "Erste Rechnung im Geschäftsjahr 2027/28. Sie erhält die Nummer 202728-001."; null when
 * the document is not the first of its year or the sequence never gave a number.
 */
export function firstOfYearHint(
  t: T,
  kind: DocumentSequence,
  next: NextNumber | undefined,
): string | null {
  if (next?.new_year !== true) return null;
  const period =
    next.start_month === JANUARY
      ? t("documents.firstOfYear.calendarYear", { year: next.year_label })
      : t("documents.firstOfYear.fiscalYear", { year: next.year_label });
  return t(`documents.firstOfYear.${kind}`, { period, number: next.number });
}
