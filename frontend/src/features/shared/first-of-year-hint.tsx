import { useQuery } from "@tanstack/react-query";
import { InfoIcon } from "lucide-react";

import { useI18n } from "@/components/i18n/use-i18n";
import { nextNumberQuery, type DocumentSequence } from "@/features/shared/next-number-api";
import { firstOfYearHint } from "@/features/shared/next-number-model";

/**
 * Information in the issue dialog when the document starts a new (fiscal) year of its
 * sequence (ADR 0047). ``on`` is the document date, empty for today.
 */
export function FirstOfYearHint({
  kind,
  on,
}: {
  readonly kind: DocumentSequence;
  readonly on: string;
}) {
  const { t } = useI18n();
  const next = useQuery(nextNumberQuery(kind, on));
  const hint = firstOfYearHint(t, kind, next.data);
  if (hint === null) return null;
  return (
    <p
      className="flex items-start gap-2 rounded-md bg-accent px-3 py-2 text-sm text-accent-foreground"
      data-testid="first-of-year"
    >
      <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {hint}
    </p>
  );
}
