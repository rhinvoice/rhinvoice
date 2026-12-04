import { queryOptions, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type components } from "@/api/client";
import { CURRENCIES_KEY, type Currency } from "@/features/shared/currencies-api";
import { useIdempotentMutation } from "@/features/shared/use-idempotent-mutation";

export type CurrencyCode = components["schemas"]["CurrencyCodeResponse"];
export {
  currenciesQuery,
  type Currency,
  type OfferedCurrency,
} from "@/features/shared/currencies-api";

/** The ISO 4217 currencies an invoice may use; the list changes with a release only. */
export const currencyCodesQuery = queryOptions({
  queryKey: [...CURRENCIES_KEY, "codes"] as const,
  queryFn: () => unwrap(api.GET("/api/currencies/codes")),
  staleTime: Number.POSITIVE_INFINITY,
});

/** Selects everywhere show the currencies: they are read anew after a change. */
function useCurrenciesChanged() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: CURRENCIES_KEY });
}

/** Offer currencies at the end of the list; hidden ones come back. */
export function useAddCurrencies() {
  const changed = useCurrenciesChanged();
  return useIdempotentMutation({
    mutationFn: (codes: readonly Currency[], { headers }) =>
      unwrap(api.POST("/api/currencies", { body: { codes: [...codes] }, headers })),
    onSuccess: changed,
  });
}

/** Delete a currency nothing uses, else hide it; the answer says which. */
export function useRemoveCurrency() {
  const changed = useCurrenciesChanged();
  return useIdempotentMutation({
    mutationFn: (code: Currency, { headers }) =>
      unwrap(api.POST("/api/currencies/{code}/remove", { params: { path: { code } }, headers })),
    onSuccess: changed,
  });
}

/** Put the currencies offered in a new order (every one of them, each once). */
export function useOrderCurrencies() {
  const changed = useCurrenciesChanged();
  return useIdempotentMutation({
    mutationFn: (codes: readonly Currency[], { headers }) =>
      unwrap(api.PUT("/api/currencies/order", { body: { codes: [...codes] }, headers })),
    onSuccess: changed,
  });
}
