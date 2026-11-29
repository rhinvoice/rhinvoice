import { describe, expect, it } from "vitest";

import { firstOfYearHint } from "@/features/shared/next-number-model";
import { translatorFor } from "@/lib/i18n";

const NEW_FISCAL_YEAR = {
  number: "202728-001",
  new_year: true,
  year_label: "2027/28",
  start_month: 10,
};
const NEW_YEAR = { number: "R20270001", new_year: true, year_label: "2027", start_month: 1 };

describe("firstOfYearHint", () => {
  it("names the fiscal year and the number", () => {
    expect(firstOfYearHint(translatorFor("de-CH"), "invoice", NEW_FISCAL_YEAR)).toBe(
      "Erste Rechnung im Geschäftsjahr 2027/28. Sie erhält die Nummer 202728-001.",
    );
    expect(firstOfYearHint(translatorFor("en"), "quote", NEW_FISCAL_YEAR)).toBe(
      "First quote of the fiscal year 2027/28. It gets the number 202728-001.",
    );
  });

  it("speaks of the year when the fiscal year is the calendar year", () => {
    expect(firstOfYearHint(translatorFor("de-DE"), "quote", NEW_YEAR)).toBe(
      "Erstes Angebot im Jahr 2027. Es erhält die Nummer R20270001.",
    );
    expect(firstOfYearHint(translatorFor("fr-CH"), "cancellation", NEW_YEAR)).toBe(
      "Première facture d’annulation de l’année 2027. Elle reçoit le numéro R20270001.",
    );
    expect(firstOfYearHint(translatorFor("it-CH"), "invoice", NEW_YEAR)).toBe(
      "Prima fattura dell’anno 2027. Riceve il numero R20270001.",
    );
  });

  it("stays silent within a year and before the answer", () => {
    expect(
      firstOfYearHint(translatorFor("de-CH"), "invoice", { ...NEW_YEAR, new_year: false }),
    ).toBeNull();
    expect(firstOfYearHint(translatorFor("de-CH"), "invoice", undefined)).toBeNull();
  });
});
