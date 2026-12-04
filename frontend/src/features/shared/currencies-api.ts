import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";

import { api, unwrap, type components } from "@/api/client";

/** Currency queries that several features read; mutations live in features/currencies. */
export type OfferedCurrency = components["schemas"]["CurrencyResponse"];
/** An ISO 4217 code an invoice may use (ADR 0048). */
export type Currency = OfferedCurrency["code"];

export const CURRENCIES_KEY = ["currencies"] as const;

/** The installation's currencies, hidden ones too, in their order (ADR 0048). */
export const currenciesQuery = queryOptions({
  queryKey: CURRENCIES_KEY,
  queryFn: () => unwrap(api.GET("/api/currencies")),
  staleTime: 60_000,
});

/** Whether a text is one of the ISO codes the API accepts. */
export function isCurrencyCode(value: string): value is Currency {
  return /^[A-Z]{3}$/.test(value);
}

/** A form field holding a currency of the list (checked against it by the server). */
export const currencyField = z.custom<Currency>(
  (value) => typeof value === "string" && isCurrencyCode(value),
);
