import type { Currency, OfferedCurrency } from "@/features/shared/currencies-api";

/**
 * The currencies a select offers: those not hidden, in their order, and the one a record has
 * already (``kept``) even when it is hidden, so that it stays chosen (ADR 0048).
 */
export function currencyChoices(
  listed: readonly OfferedCurrency[],
  kept: Currency | "" | null = null,
): readonly { readonly code: Currency; readonly hidden: boolean }[] {
  const shown = listed.filter((entry) => !entry.hidden || entry.code === kept);
  const choices = shown.map((entry) => ({ code: entry.code, hidden: entry.hidden }));
  if (kept !== null && kept !== "" && !choices.some((entry) => entry.code === kept)) {
    // Not listed at all (e.g. before the list loaded): still shown, so nothing changes silently.
    return [...choices, { code: kept, hidden: true }];
  }
  return choices;
}

/** The currency's name in the user's language, e.g. "US-Dollar"; the code where none is known. */
export function currencyName(code: string, locale: string): string {
  try {
    // With the fallback "code", an unknown currency names itself: never undefined.
    return String(new Intl.DisplayNames([locale], { type: "currency", fallback: "code" }).of(code));
  } catch {
    return code;
  }
}
