import { describe, expect, it } from "vitest";

import { currencyChoices, currencyName } from "@/features/shared/currency-model";

const LISTED = [
  { code: "EUR", hidden: false, in_use: true, company_currency: true, minor_units: 2 },
  { code: "GBP", hidden: true, in_use: true, company_currency: false, minor_units: 2 },
  { code: "CHF", hidden: false, in_use: false, company_currency: false, minor_units: 2 },
] as const;

describe("currencyChoices", () => {
  it("offers the currencies not hidden, in their order", () => {
    expect(currencyChoices(LISTED)).toEqual([
      { code: "EUR", hidden: false },
      { code: "CHF", hidden: false },
    ]);
    expect(currencyChoices(LISTED, "")).toEqual(currencyChoices(LISTED));
  });

  it("keeps the record's currency, also a hidden one or one not loaded yet", () => {
    expect(currencyChoices(LISTED, "GBP")).toEqual([
      { code: "EUR", hidden: false },
      { code: "GBP", hidden: true },
      { code: "CHF", hidden: false },
    ]);
    expect(currencyChoices([], "USD")).toEqual([{ code: "USD", hidden: true }]);
  });
});

describe("currencyName", () => {
  it("names a currency in the user's language", () => {
    expect(currencyName("USD", "de-CH")).toBe("US-Dollar");
    expect(currencyName("CHF", "fr-CH")).toBe("franc suisse");
  });

  it("falls back to the code", () => {
    expect(currencyName("XYZ", "de-CH")).toBe("XYZ");
    expect(currencyName("USD", "not a locale!")).toBe("USD");
  });
});
