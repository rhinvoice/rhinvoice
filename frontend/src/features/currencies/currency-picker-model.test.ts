import { describe, expect, it } from "vitest";

import { pickerEntries } from "@/features/currencies/currency-picker-model";

const CODES = [
  { code: "CHF", name: "Swiss Franc", minor_units: 2 },
  { code: "EUR", name: "Euro", minor_units: 2 },
  { code: "GBP", name: "Pound Sterling", minor_units: 2 },
  { code: "JPY", name: "Yen", minor_units: 0 },
  { code: "USD", name: "US Dollar", minor_units: 2 },
] as const;

const LISTED = [
  { code: "CHF", hidden: false, in_use: true, company_currency: true, minor_units: 2 },
  { code: "EUR", hidden: false, in_use: false, company_currency: false, minor_units: 2 },
  { code: "GBP", hidden: true, in_use: true, company_currency: false, minor_units: 2 },
] as const;

describe("pickerEntries", () => {
  it("offers the hidden currencies first, then those not listed by name", () => {
    expect(pickerEntries(CODES, LISTED, "", "de-CH")).toEqual([
      { code: "GBP", name: "Britisches Pfund", hidden: true },
      { code: "JPY", name: "Japanischer Yen", hidden: false },
      { code: "USD", name: "US-Dollar", hidden: false },
    ]);
  });

  it("finds a currency by code or name, whatever the case and accents", () => {
    expect(pickerEntries(CODES, LISTED, " usd ", "en").map((entry) => entry.code)).toEqual(["USD"]);
    expect(pickerEntries(CODES, LISTED, "YÉN", "fr").map((entry) => entry.code)).toEqual(["JPY"]);
    expect(pickerEntries(CODES, LISTED, "rupee", "en")).toEqual([]);
  });
});
