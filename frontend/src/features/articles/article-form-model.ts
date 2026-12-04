import type { Path } from "react-hook-form";
import { z } from "zod";

import type { Article, ArticleRequest } from "@/features/articles/api";
import type { Currency, OfferedCurrency } from "@/features/shared/currencies-api";
import { fields, toApiDecimal } from "@/features/shared/form-schema";
import { taxChoice, taxChoiceOf, taxChoiceToRequest } from "@/features/shared/tax-rate-model";
import { formatDecimalInput } from "@/lib/format";
import type { T } from "@/lib/i18n";
import type { Locale } from "@/lib/locale";

export const SUPPLIES = ["service", "goods"] as const;
export const MAX_PRICE = 99_999_999.9999;

/**
 * The currencies offered, the company's first (ADR 0048): a company in Germany or Austria
 * enters and sees euros first.
 */
export function priceCurrencies(
  listed: readonly OfferedCurrency[],
  first: Currency | undefined,
): readonly Currency[] {
  const offered = listed.filter((entry) => !entry.hidden).map((entry) => entry.code);
  return first === undefined ? offered : [first, ...offered.filter((code) => code !== first)];
}

/**
 * The price fields of the form (variant 3B): the company's currency always, then those with a
 * price, in the order of ``currencies``; a price in a currency no longer offered stays last.
 */
export function shownPrices(
  prices: Readonly<Record<string, string>>,
  currencies: readonly Currency[],
): readonly string[] {
  const [first] = currencies;
  const listed = currencies.filter((code) => code === first || code in prices);
  return [...listed, ...Object.keys(prices).filter((code) => !listed.includes(code as Currency))];
}

/** The currencies a price can still be added in. */
export function addablePrices(
  prices: Readonly<Record<string, string>>,
  currencies: readonly Currency[],
): readonly Currency[] {
  const shown = shownPrices(prices, currencies);
  return currencies.filter((code) => !shown.includes(code));
}

export function articleSchema(t: T, locale: Locale) {
  const f = fields(t, locale);
  return z.object({
    number: f.optionalText(30),
    name: f.requiredText(120),
    description: f.optionalText(4000),
    group: f.optionalText(50),
    /** The id of one of the company's units (ADR 0046). */
    unit: z.string().min(1, t("validation.required")),
    /** A rate id, PASS_THROUGH, or "" for the default rate (ADR 0044). */
    tax: taxChoice,
    supply: z.enum(SUPPLIES),
    /** The price per currency code as typed; "" for none. */
    prices: z.record(z.string(), f.decimal({ max: MAX_PRICE, decimals: 4 })),
  });
}

export type ArticleFormValues = z.infer<ReturnType<typeof articleSchema>>;

export const ARTICLE_FIELD_ORDER: readonly (keyof ArticleFormValues)[] = [
  "name",
  "number",
  "description",
  "group",
  "unit",
  "tax",
  "supply",
  "prices",
];

/** A new article in ``unit``, the first unit offered. */
export function emptyArticle(unit = ""): ArticleFormValues {
  return {
    number: "",
    name: "",
    description: "",
    group: "",
    unit,
    tax: "",
    supply: "service",
    prices: {},
  };
}

function priceInput(value: string, locale: Locale): string {
  return formatDecimalInput(value, locale);
}

export function articleToForm(article: Article, locale: Locale): ArticleFormValues {
  return {
    number: article.number,
    name: article.name,
    description: article.description,
    group: article.group,
    unit: article.unit_id,
    tax: taxChoiceOf(article),
    supply: article.supply,
    prices: Object.fromEntries(
      Object.entries(article.prices).map(([code, price]) => [code, priceInput(price, locale)]),
    ),
  };
}

/** A copy of the article without its number: saving takes the next one of the sequence. */
export function copiedArticle(article: Article, locale: Locale): ArticleFormValues {
  return { ...articleToForm(article, locale), number: "" };
}

export function formToRequest(values: ArticleFormValues, locale: Locale): ArticleRequest {
  const prices: ArticleRequest["prices"] = {};
  for (const [code, price] of Object.entries(values.prices)) {
    if (price !== "") prices[code] = toApiDecimal(price, locale);
  }
  return {
    number: values.number,
    name: values.name,
    description: values.description,
    group: values.group,
    unit_id: values.unit,
    ...taxChoiceToRequest(values.tax),
    supply: values.supply,
    prices,
  };
}

export function articleFieldFor(apiField: string): Path<ArticleFormValues> | null {
  if (apiField.startsWith("prices.")) return apiField as Path<ArticleFormValues>;
  if (apiField === "tax_rate_id" || apiField === "pass_through") return "tax";
  if (apiField === "unit_id") return "unit";
  return apiField in emptyArticle() ? (apiField as Path<ArticleFormValues>) : null;
}
