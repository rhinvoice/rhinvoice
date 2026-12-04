import type { Currency, CurrencyCode, OfferedCurrency } from "@/features/currencies/api";
import { currencyName } from "@/features/shared/currency-model";

export interface PickerEntry {
  readonly code: Currency;
  readonly name: string;
  /** Hidden in the list: taking it shows it again. */
  readonly hidden: boolean;
}

/**
 * What the picker offers (ADR 0048): the hidden currencies first, then every ISO currency the
 * installation does not list yet, by name in the user's language; ``search`` matches code or
 * name, whatever the case and accents.
 */
export function pickerEntries(
  codes: readonly CurrencyCode[],
  listed: readonly OfferedCurrency[],
  search: string,
  locale: string,
): readonly PickerEntry[] {
  const known = new Map(listed.map((entry) => [entry.code, entry.hidden]));
  const entries = codes
    .filter((entry) => known.get(entry.code) !== false)
    .map((entry) => ({
      code: entry.code,
      name: currencyName(entry.code, locale),
      hidden: known.get(entry.code) === true,
    }));
  const wanted = fold(search.trim());
  const matching =
    wanted === ""
      ? entries
      : entries.filter(
          (entry) => fold(entry.code).includes(wanted) || fold(entry.name).includes(wanted),
        );
  const collator = new Intl.Collator(locale);
  return [...matching].sort(
    (first, second) =>
      Number(second.hidden) - Number(first.hidden) || collator.compare(first.name, second.name),
  );
}

function fold(text: string): string {
  return text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLocaleLowerCase();
}
