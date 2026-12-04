import { describe, expect, it } from "vitest";

import {
  levelProblems,
  toInput,
  toRequest,
  type LevelInput,
} from "@/features/dunning/dunning-levels-model";

const LEVEL = {
  level: 1,
  days_after_due: 7,
  payment_days: 10,
  fees: { EUR: "5.00" },
  text_de: "Bitte",
  text_en: "Please",
  text_fr: "Veuillez",
  text_it: "Vi preghiamo",
};

function input(fees: Record<string, string>, overrides: Partial<LevelInput> = {}): LevelInput {
  return { ...toInput(LEVEL, ["CHF"]), fees, ...overrides };
}

describe("dunning levels", () => {
  it("offer a fee for each currency and keep the ones set", () => {
    expect(toInput(LEVEL, ["CHF", "EUR"])).toEqual({
      ...LEVEL,
      days_after_due: "7",
      payment_days: "10",
      fees: { CHF: "0", EUR: "5.00" },
    });
    // A hidden currency with a fee keeps its field.
    expect(Object.keys(toInput(LEVEL, ["CHF"]).fees)).toEqual(["CHF", "EUR"]);
  });

  it("send the fees set, in the decimals of their currency", () => {
    const typed = input({ CHF: "12,5", EUR: "0", JPY: "500" }, { days_after_due: " 0 " });
    expect(toRequest(typed)).toEqual({
      ...LEVEL,
      days_after_due: 0,
      fees: { CHF: "12.50", JPY: "500" },
    });
  });

  it("name every field that is wrong", () => {
    expect(levelProblems([input({ CHF: "0" })])).toEqual(new Map());
    expect(
      levelProblems([
        input({ CHF: "1000", JPY: "100000" }, { days_after_due: "365", payment_days: "1" }),
      ]),
    ).toEqual(new Map());
    const problems = levelProblems([
      input({}),
      input(
        { CHF: "12.33", JPY: "12.5" },
        {
          days_after_due: "",
          payment_days: "0",
          text_de: "x".repeat(2001),
          text_en: "x".repeat(2001),
          text_fr: "x".repeat(2001),
          text_it: "x".repeat(2001),
        },
      ),
      input({ EUR: "1000.05", JPY: "100001" }, { days_after_due: "366", payment_days: "1e2" }),
    ]);
    expect(Object.fromEntries(problems)).toEqual({
      "1.days_after_due": "days",
      "1.payment_days": "paymentDays",
      "1.fees.CHF": "fee",
      "1.fees.JPY": "feeWhole",
      "1.text_de": "text",
      "1.text_en": "text",
      "1.text_fr": "text",
      "1.text_it": "text",
      "2.days_after_due": "days",
      "2.payment_days": "paymentDays",
      "2.fees.EUR": "fee",
      "2.fees.JPY": "feeWhole",
    });
  });

  it("refuse fees that are no amount", () => {
    expect(levelProblems([input({ CHF: "abc" })]).get("0.fees.CHF")).toBe("fee");
    expect(levelProblems([input({ CHF: "-5" })]).get("0.fees.CHF")).toBe("fee");
    expect(toRequest(input({ CHF: "abc" })).fees).toEqual({});
  });
});
