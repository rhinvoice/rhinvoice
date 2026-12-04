import { describe, expect, it } from "vitest";

import {
  articleFieldFor,
  articleSchema,
  articleToForm,
  copiedArticle,
  emptyArticle,
  formToRequest,
  priceCurrencies,
  shownPrices,
  addablePrices,
} from "@/features/articles/article-form-model";
import type { Article } from "@/features/articles/api";
import { translatorFor } from "@/lib/i18n";

const schema = articleSchema(translatorFor("de-DE"), "de-DE");

const ARTICLE: Article = {
  id: "1",
  number: "1",
  name: "Beratung",
  description: "",
  group: "",
  unit_id: "unit-hours",
  tax_rate_id: "0b5e2c4e-7f1a-4c1e-9d55-3a6f8e2b9c10",
  tax_category: "standard",
  supply: "goods",
  prices: { CHF: "150.00" },
  archived: false,
  created_at: "2026-01-01T00:00:00Z",
};

describe("article form", () => {
  it("validates name and prices", () => {
    expect(schema.safeParse(emptyArticle("unit-hours")).success).toBe(false);
    // An article has a unit.
    expect(schema.safeParse({ ...emptyArticle(), name: "Beratung" }).success).toBe(false);
    const ok = {
      ...emptyArticle("unit-hours"),
      name: "Beratung",
      prices: { CHF: "1.234,5", EUR: "" },
    };
    expect(schema.safeParse(ok).success).toBe(true);
    expect(schema.safeParse({ ...ok, prices: { CHF: "1,00001" } }).success).toBe(false);
    expect(schema.safeParse({ ...ok, prices: { USD: "-5" } }).success).toBe(false);
  });

  it("builds requests with canonical prices", () => {
    const request = formToRequest(
      { ...emptyArticle(), name: "Beratung", prices: { CHF: "1.234,5", EUR: "" } },
      "de-DE",
    );
    expect(request.prices).toEqual({ CHF: "1234.5" });
    expect(request).toMatchObject({ tax_rate_id: null, pass_through: false, unit_id: "" });
    expect(formToRequest({ ...emptyArticle("unit-hours"), name: "X" }, "de-DE").unit_id).toBe(
      "unit-hours",
    );
    expect(
      formToRequest({ ...emptyArticle(), name: "X", tax: "pass_through" }, "de-DE"),
    ).toMatchObject({ tax_rate_id: null, pass_through: true });
    expect(
      formToRequest({ ...emptyArticle(), name: "X", prices: { JPY: "1500" } }, "de-DE").prices,
    ).toEqual({ JPY: "1500" });
  });

  it("formats prices for editing", () => {
    const form = articleToForm(ARTICLE, "de-DE");
    expect(form.prices).toEqual({ CHF: "150,00" });
    expect(form.supply).toBe("goods");
    expect(form.unit).toBe("unit-hours");
    expect(form.tax).toBe("0b5e2c4e-7f1a-4c1e-9d55-3a6f8e2b9c10");
  });

  it("copies an article without its number", () => {
    expect(copiedArticle(ARTICLE, "de-DE")).toEqual({
      ...articleToForm(ARTICLE, "de-DE"),
      number: "",
    });
  });

  it("maps API error fields", () => {
    expect(articleFieldFor("prices.CHF")).toBe("prices.CHF");
    expect(articleFieldFor("prices.USD")).toBe("prices.USD");
    expect(articleFieldFor("name")).toBe("name");
    expect(articleFieldFor("tax_rate_id")).toBe("tax");
    expect(articleFieldFor("pass_through")).toBe("tax");
    expect(articleFieldFor("unit_id")).toBe("unit");
    expect(articleFieldFor("x")).toBeNull();
  });
});

const LISTED = [
  { code: "CHF", hidden: false, in_use: false, company_currency: false, minor_units: 2 },
  { code: "USD", hidden: false, in_use: false, company_currency: false, minor_units: 2 },
  { code: "GBP", hidden: true, in_use: true, company_currency: false, minor_units: 2 },
  { code: "EUR", hidden: false, in_use: false, company_currency: true, minor_units: 2 },
] as const;

describe("priceCurrencies", () => {
  it("puts the company's currency first, then the others offered in their order", () => {
    expect(priceCurrencies(LISTED, "EUR")).toEqual(["EUR", "CHF", "USD"]);
    // Before the company is loaded or set up.
    expect(priceCurrencies(LISTED, undefined)).toEqual(["CHF", "USD", "EUR"]);
  });
});

describe("shownPrices", () => {
  it("shows the company's currency and those with a price (variant 3B)", () => {
    const currencies = priceCurrencies(LISTED, "EUR");
    expect(shownPrices({}, currencies)).toEqual(["EUR"]);
    expect(shownPrices({ USD: "10", CHF: "" }, currencies)).toEqual(["EUR", "CHF", "USD"]);
    // A price in a currency that is hidden meanwhile stays, last.
    expect(shownPrices({ GBP: "8" }, currencies)).toEqual(["EUR", "GBP"]);
    expect(addablePrices({ USD: "10" }, currencies)).toEqual(["CHF"]);
    expect(addablePrices({}, [])).toEqual([]);
  });
});
