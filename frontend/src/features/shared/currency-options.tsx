import { useQuery } from "@tanstack/react-query";

import { useI18n } from "@/components/i18n/use-i18n";
import { currenciesQuery, type Currency } from "@/features/shared/currencies-api";
import { currencyChoices } from "@/features/shared/currency-model";

/**
 * The options of a currency select (ADR 0048): the currencies the installation offers, in its
 * order; a hidden one only where the record has it already (``kept``), marked as such.
 */
export function CurrencyOptions({ kept = null }: { readonly kept?: Currency | "" | null }) {
  const { t } = useI18n();
  const listed = useQuery(currenciesQuery);
  return currencyChoices(listed.data ?? [], kept).map((choice) => (
    <option key={choice.code} value={choice.code}>
      {choice.hidden ? t("currencies.codeHidden", { code: choice.code }) : choice.code}
    </option>
  ));
}
