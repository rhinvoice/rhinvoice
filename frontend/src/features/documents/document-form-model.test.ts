import type { FieldErrors } from "react-hook-form";
import { describe, expect, it } from "vitest";

import type { ArticleOption, CustomerOption } from "@/features/documents/api";
import {
  customerDefaults,
  documentFieldFor,
  documentSchema,
  pricesInOtherCurrency,
  rateToForm,
  documentSummaryItems,
  documentToForm,
  emptyDocument,
  emptyLine,
  lineLabel,
  fieldId,
  customerVatHint,
  formToDraft,
  linePercents,
  ownTreatment,
  goodsHintKey,
  hasSupply,
  isBlankLine,
  lineFromArticle,
  lineToForm,
  articleFromLine,
  canSaveAsArticle,
  MAX_LINES,
  type DocumentFormValues,
  type LineFormValues,
  type StoredLine,
} from "@/features/documents/document-form-model";
import type { Company } from "@/features/shared/company-api";
import { PASS_THROUGH } from "@/features/shared/tax-rate-model";
import { translatorFor } from "@/lib/i18n";
import { SWISS_PROFILE } from "@/test/country-profiles";
import { DOCUMENT as DETAIL, RATE_ID as RATE } from "@/test/documents";

const t = translatorFor("de-CH");
const schema = documentSchema(t, "de-CH");

const ADDRESS = {
  street: "Bahnhofstrasse",
  house_number: "1",
  supplement: "",
  postal_code: "8001",
  city: "Zürich",
  country: "CH",
} as const;

const COMPANY: Company = {
  id: "c",
  name: "Muster GmbH",
  address: ADDRESS,
  country: "CH",
  default_currency: "CHF",
  default_language: "de",
  email: null,
  phone: "",
  website: "",
  vat_number: null,
  tax_number: "",
  commercial_register: "",
  small_business: false,
  cash_rounding: true,
  payment_terms_days: 30,
  accent_hue: 250,
  profile: SWISS_PROFILE,
};

const CUSTOMER: CustomerOption = {
  id: "k",
  number: "1001",
  kind: "company",
  display_name: "Beispiel AG",
  company_name: "Beispiel AG",
  salutation: "",
  first_name: "",
  last_name: "",
  department: "",
  contact_person: "",
  address: ADDRESS,
  delivery_address: null,
  email: null,
  phone: "",
  vat_number: null,
  buyer_reference: "",
  group: "",
  default_currency: null,
  default_language: null,
  tax_exempt: false,
  default_discount: "0",
  payment_terms_days: null,
  print_layout_id: null,
  note: "",
  archived: false,
  created_at: "2026-01-01T00:00:00Z",
};

function valid(overrides: Partial<DocumentFormValues> = {}): DocumentFormValues {
  return {
    ...emptyDocument(COMPANY),
    customer_id: "k",
    lines: [{ ...emptyLine(), key: "a", description: "Beratung", unit_price: "150" }],
    ...overrides,
  };
}

function issues(values: DocumentFormValues): Record<string, string> {
  const result = schema.safeParse(values);
  if (result.success) return {};
  return Object.fromEntries(
    result.error.issues.map((issue) => [issue.path.join("."), issue.message]),
  );
}

describe("document form", () => {
  it("starts with the company defaults and one empty line", () => {
    const empty = emptyDocument({ ...COMPANY, default_currency: "EUR", default_language: "en" });
    expect(empty).toMatchObject({
      currency: "EUR",
      language: "en",
      customer_id: "",
      issue_date: "",
    });
    expect(emptyDocument(COMPANY, "2026-10-29").issue_date).toBe("2026-10-29");
    expect(empty.lines).toHaveLength(1);
    expect(emptyLine()).toMatchObject({ kind: "item", quantity: "1", unit: "" });
    // A position takes the first unit offered; a text line has none.
    expect(emptyLine("item", "unit-pieces").unit).toBe("unit-pieces");
    expect(emptyLine("text", "unit-pieces")).toMatchObject({
      kind: "text",
      quantity: "",
      unit: "",
    });
    expect(emptyDocument(COMPANY, "", "unit-pieces").lines[0]?.unit).toBe("unit-pieces");
    expect(emptyLine().key).not.toBe(emptyLine().key);
  });

  it("tells a line still as added from one with content", () => {
    expect(isBlankLine(emptyLine())).toBe(true);
    expect(isBlankLine({ ...emptyLine("text"), key: "other" })).toBe(true);
    expect(isBlankLine({ ...emptyLine(), description: "Beratung" })).toBe(false);
    expect(isBlankLine({ ...emptyLine(), quantity: "2" })).toBe(false);
    expect(isBlankLine({ ...emptyLine(), article_id: "a" })).toBe(false);
    // Measured against the unit new lines take.
    expect(isBlankLine(emptyLine("item", "unit-pieces"), "unit-pieces")).toBe(true);
    expect(isBlankLine(emptyLine("item", "unit-hours"), "unit-pieces")).toBe(false);
  });

  it("accepts a valid draft", () => {
    expect(issues(valid())).toEqual({});
  });

  it("takes a rate, a pass-through item or the default rate as the tax choice", () => {
    const line = { ...emptyLine(), key: "x", description: "Beratung" };
    for (const tax of ["", PASS_THROUGH, RATE]) {
      expect(issues(valid({ lines: [{ ...line, tax }] }))).toEqual({});
    }
    expect(Object.keys(issues(valid({ lines: [{ ...line, tax: "reduced" }] })))).toEqual([
      "lines.0.tax",
    ]);
  });

  it("requires a customer and descriptions", () => {
    const text = { ...emptyLine("text"), key: "t" };
    const item = { ...emptyLine(), key: "i", quantity: "" };
    expect(issues(valid({ customer_id: "", lines: [text, item] }))).toEqual({
      customer_id: "Bitte wählen Sie einen Kunden.",
      "lines.0.description": "Bitte ausfüllen.",
      "lines.1.description": "Bitte ausfüllen.",
      "lines.1.quantity": "Bitte ausfüllen.",
    });
  });

  it("allows negative quantities but not negative prices", () => {
    const line = { ...emptyLine(), key: "x", description: "Gutschrift" };
    expect(issues(valid({ lines: [{ ...line, quantity: "-2", unit_price: "10" }] }))).toEqual({});
    // ICU versions group de-CH digits with ’ or ', so compare with one of them.
    expect(
      issues(valid({ lines: [{ ...line, unit_price: "-10" }] }))["lines.0.unit_price"]?.replace(
        /\u2019/g,
        "'",
      ),
    ).toBe("Bitte eine Zahl von 0 bis 99'999'999.9999 eingeben.");
    expect(issues(valid({ lines: [{ ...line, quantity: "1.23456" }] }))).toEqual({
      "lines.0.quantity": "Höchstens 4 Nachkommastellen.",
    });
  });

  it("checks discount, dates and the reason of a manual tax treatment", () => {
    expect(issues(valid({ discount_value: "120" }))).toEqual({
      discount_value: "Bitte einen Wert zwischen 0 und 100 eingeben.",
    });
    expect(issues(valid({ discount_kind: "amount", discount_value: "120" }))).toEqual({});
    expect(issues(valid({ discount_value: "12,5" }))).toEqual({});
    // Pass-through items alone take no discount; with a taxed line or a text they do.
    const fee = {
      ...emptyLine(),
      key: "f",
      description: "Gebühr",
      tax: PASS_THROUGH,
    };
    const text = { ...emptyLine("text"), key: "t", description: "Hinweis" };
    const taxed = { ...emptyLine(), key: "b", description: "Beratung" };
    const refused = {
      discount_value:
        "Durchlaufende Posten erhalten keinen Rabatt; ohne andere Positionen bleibt er wirkungslos.",
    };
    expect(issues(valid({ discount_value: "10", lines: [fee, text] }))).toEqual(refused);
    expect(
      issues(valid({ discount_kind: "amount", discount_value: "0,01", lines: [fee] })),
    ).toEqual(refused);
    expect(issues(valid({ discount_value: "10", lines: [fee, taxed] }))).toEqual({});
    expect(issues(valid({ discount_value: "0", lines: [fee] }))).toEqual({});
    expect(issues(valid({ discount_value: "", lines: [fee] }))).toEqual({});
    expect(issues(valid({ discount_value: "10", lines: [text] }))).toEqual({});
    expect(issues(valid({ issue_date: "2026-02-01", due_date: "2026-01-31" }))).toEqual({
      due_date: "Das Fälligkeitsdatum liegt vor dem Datum.",
    });
    expect(issues(valid({ issue_date: "2026-02-01", due_date: "2026-02-01" }))).toEqual({});
    expect(issues(valid({ service_from: "2026-02-01", service_to: "2026-01-01" }))).toEqual({
      service_to: "Der Leistungszeitraum endet vor seinem Beginn.",
    });
    expect(issues(valid({ service_from: "2026-01-01", service_to: "2026-01-01" }))).toEqual({});
    expect(issues(valid({ treatment: "export" }))).toEqual({
      override_reason: "Bitte begründen Sie die manuelle Wahl.",
    });
    expect(issues(valid({ treatment: "export", override_reason: "Ausfuhr" }))).toEqual({});
  });

  it("limits the number of lines", () => {
    const lines = Array.from({ length: MAX_LINES + 1 }, (_, index) => ({
      ...emptyLine("text"),
      key: String(index),
      description: "x",
    }));
    expect(issues(valid({ lines }))).toEqual({
      lines: "Ein Dokument hat höchstens 500 Positionen.",
    });
  });
});

describe("customer and article defaults", () => {
  it("takes currency, language and discount from the customer", () => {
    expect(customerDefaults(CUSTOMER, COMPANY, "de-CH")).toEqual({
      customer_id: "k",
      currency: "CHF",
      language: "de",
      discount_value: "",
    });
    expect(
      customerDefaults(
        { ...CUSTOMER, default_currency: "EUR", default_language: "en", default_discount: "2.50" },
        COMPANY,
        "de-DE",
      ),
    ).toEqual({ customer_id: "k", currency: "EUR", language: "en", discount_value: "2,5" });
  });

  it("fills a line from an article in the document currency", () => {
    const article: ArticleOption = {
      id: "a1",
      number: "A-1",
      name: "Wartung",
      description: "pro Stunde",
      group: "",
      unit_id: "unit-hours",
      tax_rate_id: RATE,
      tax_category: "standard",
      supply: "goods",
      prices: { CHF: "120.00" },
      archived: false,
      created_at: "2026-01-01T00:00:00Z",
    };
    const line = { ...emptyLine("text"), key: "x", unit_price: "5" };
    expect(lineFromArticle(line, article, "CHF", "de-CH")).toEqual({
      ...line,
      kind: "item",
      description: "Wartung",
      details: "pro Stunde",
      unit: "unit-hours",
      unit_price: "120.00",
      tax: RATE,
      supply: "goods",
      article_id: "a1",
    });
    // No EUR price: the typed price stays.
    expect(lineFromArticle(line, article, "EUR", "de-CH").unit_price).toBe("5");
  });

  it("turns a typed position into an article", () => {
    const line = {
      ...emptyLine(),
      key: "x",
      description: " Rasenpflege ",
      details: "pro Stunde",
      unit: "unit-hours",
      unit_price: "1’085.5",
      supply: "service" as const,
    };
    expect(canSaveAsArticle(line)).toBe(true);
    expect(articleFromLine(line, "CHF", "de-CH")).toEqual({
      number: "",
      name: "Rasenpflege",
      description: "pro Stunde",
      group: "",
      unit_id: "unit-hours",
      tax_rate_id: null,
      pass_through: false,
      supply: "service",
      prices: { CHF: "1085.5" },
    });
    expect(articleFromLine({ ...line, unit_price: " " }, "EUR", "de-CH").prices).toEqual({});
  });

  it("offers to save only typed positions with a name that fits and a unit", () => {
    const line = { ...emptyLine("item", "unit-hours"), key: "x", description: "Rasenpflege" };
    expect(canSaveAsArticle(line)).toBe(true);
    expect(canSaveAsArticle({ ...line, kind: "text" })).toBe(false);
    expect(canSaveAsArticle({ ...line, article_id: "a1" })).toBe(false);
    expect(canSaveAsArticle({ ...line, description: "  " })).toBe(false);
    expect(canSaveAsArticle({ ...line, description: "x".repeat(120) })).toBe(true);
    expect(canSaveAsArticle({ ...line, description: "x".repeat(121) })).toBe(false);
    expect(canSaveAsArticle({ ...line, unit: "" })).toBe(false);
  });
});

describe("conversion", () => {
  it("formats a stored draft for editing", () => {
    const form = documentToForm(DETAIL, "de-DE");
    expect(form).toMatchObject({
      currency: "EUR",
      price_mode: "gross",
      issue_date: "2026-01-05",
      due_date: "",
      service_to: "2026-01-31",
      discount_value: "50",
      treatment: "export",
      override_reason: "",
      bank_account_id: "b1",
    });
    expect(documentToForm({ ...DETAIL, bank_account_id: null }, "de-DE").bank_account_id).toBe("");
    expect(form.lines).toEqual([
      {
        key: "l1",
        kind: "item",
        description: "Beratung",
        details: "",
        quantity: "1,5",
        unit: "unit-hours",
        unit_price: "1234,50",
        discount_percent: "10",
        tax: RATE,
        supply: "goods",
        article_id: "a1",
        in_total: "yes",
        alternative_to: null,
        delivers: null,
        ordered: null,
      },
      {
        key: "l2",
        kind: "text",
        description: "Phase 2",
        details: "Details",
        quantity: "",
        unit: "",
        unit_price: "",
        discount_percent: "",
        tax: "",
        supply: "service",
        article_id: null,
        in_total: "yes",
        alternative_to: null,
        delivers: null,
        ordered: null,
      },
    ]);
    const automatic = documentToForm(
      {
        ...DETAIL,
        treatment_overridden: false,
        discount_value: "0",
        issue_date: null,
        service_to: null,
      },
      "de-CH",
    );
    // A treatment of goods is never one chosen for the document.
    expect(documentToForm({ ...DETAIL, treatment: "intra_community" }, "de-DE").treatment).toBe("");
    expect(automatic).toMatchObject({
      treatment: "",
      discount_value: "",
      issue_date: "",
      service_to: "",
    });
  });

  it("names what to keep for goods leaving the country tax free", () => {
    const goods = [{ kind: "item" as const, supply: "goods" as const }];
    const services = [
      { kind: "item" as const, supply: "service" as const },
      { kind: "text" as const, supply: "goods" as const },
    ];
    expect(hasSupply(goods, "goods")).toBe(true);
    expect(hasSupply(services, "goods")).toBe(false);
    expect(hasSupply(services, "service")).toBe(true);
    expect(goodsHintKey("intra_community", goods)).toBe("documents.intraCommunityHint");
    expect(goodsHintKey("goods_export", goods)).toBe("documents.goodsExportHint");
    expect(goodsHintKey("domestic", goods)).toBeNull();
    expect(goodsHintKey(undefined, goods)).toBeNull();
    expect(goodsHintKey("goods_export", services)).toBeNull();
  });

  it("offers no VAT for goods with a tax free treatment of their own", () => {
    const percents = { [RATE]: "8.1", other: "2.6" };
    expect(ownTreatment("goods", "goods_export")).toBe("goods_export");
    expect(ownTreatment("service", "goods_export")).toBeNull();
    expect(ownTreatment("goods", null)).toBeNull();
    expect(ownTreatment("goods", undefined)).toBeNull();
    expect(linePercents(percents, "goods_export")).toEqual({ [RATE]: "0", other: "0" });
    expect(linePercents(percents, "domestic")).toBe(percents);
    expect(linePercents(percents, null)).toBe(percents);
  });

  it("says what the customer's VAT number would change", () => {
    const goods = [{ kind: "item" as const, supply: "goods" as const }];
    const mixed = [...goods, { kind: "item" as const, supply: "service" as const }];
    expect(customerVatHint(mixed, "eu", "domestic", "domestic")).toEqual({
      withNumber: "reverse_charge",
      without: "domestic",
    });
    expect(customerVatHint([], "swiss", "export", null)).toEqual({
      withNumber: "reverse_charge",
      without: "export",
    });
    expect(customerVatHint(goods, "eu", "domestic", "domestic")).toEqual({
      withNumber: "intra_community",
      without: "domestic",
    });
    expect(customerVatHint(goods, "eu", "domestic", null)).toEqual({
      withNumber: "intra_community",
      without: "domestic",
    });
    // From Switzerland goods are exported either way.
    expect(customerVatHint(goods, "swiss", "export", "goods_export")).toBeNull();
  });

  it("builds the API request with canonical numbers", () => {
    const draft = formToDraft(
      { ...documentToForm(DETAIL, "de-DE"), override_reason: "Ausfuhr" },
      "de-DE",
    );
    expect(draft).toMatchObject({
      customer_id: "k",
      issue_date: "2026-01-05",
      due_date: null,
      service_from: null,
      discount_kind: "amount",
      discount_value: "50",
      treatment_override: "export",
      override_reason: "Ausfuhr",
      bank_account_id: "b1",
    });
    expect(draft.lines).toEqual([
      {
        kind: "item",
        description: "Beratung",
        details: "",
        quantity: "1.5",
        unit_id: "unit-hours",
        unit_price: "1234.50",
        discount_percent: "10",
        tax_rate_id: RATE,
        pass_through: false,
        supply: "goods",
        article_id: "a1",
        in_total: "yes",
        alternative_to: null,
        delivers: null,
        ordered: null,
      },
      {
        kind: "text",
        description: "Phase 2",
        details: "Details",
        quantity: "1",
        unit_id: null,
        unit_price: "0",
        discount_percent: "0",
        tax_rate_id: null,
        pass_through: false,
        supply: "service",
        article_id: null,
        in_total: "yes",
        alternative_to: null,
        delivers: null,
        ordered: null,
      },
    ]);
    const plain = formToDraft(
      valid({
        lines: [{ ...emptyLine(), key: "z", description: "x", unit: "" }],
        override_reason: "ignored",
      }),
      "de-CH",
    );
    expect(plain).toMatchObject({
      discount_value: "0",
      treatment_override: null,
      override_reason: "",
      bank_account_id: null,
    });
    expect(plain.lines?.[0]).toMatchObject({
      unit_id: null,
      unit_price: "0",
      discount_percent: "0",
    });
  });

  it("names the line an alternative replaces by its index; without one it is optional", () => {
    const line = (key: string, marks: Partial<LineFormValues> = {}): LineFormValues => ({
      ...emptyLine(),
      key,
      description: key,
      ...marks,
    });
    const lines = [
      line("heading", { kind: "text" }),
      line("small"),
      line("large", { in_total: "alternative", alternative_to: "small" }),
      line("extra", { in_total: "optional" }),
      line("gone", { in_total: "alternative", alternative_to: "removed" }),
      line("chained", { in_total: "alternative", alternative_to: "extra" }),
      // Only alternatives name a line.
      line("stale", { in_total: "optional", alternative_to: "removed" }),
    ];
    const draft = formToDraft(valid({ lines }), "de-CH");
    expect(draft.lines?.map((each) => [each.in_total, each.alternative_to])).toEqual([
      ["yes", null],
      ["yes", null],
      ["alternative", 1],
      ["optional", null],
      ["optional", null],
      ["optional", null],
      ["optional", null],
    ]);
    // A stored alternative names the line by its id, which is its key in the form.
    const [first] = DETAIL.lines as [(typeof DETAIL.lines)[number]];
    const stored = documentToForm(
      {
        ...DETAIL,
        lines: [first, { ...first, id: "l3", in_total: "alternative", alternative_to: "l1" }],
      },
      "de-CH",
    );
    expect(stored.lines[1]).toMatchObject({ in_total: "alternative", alternative_to: "l1" });
    // Lines of recurring plans have no marks.
    const plan: StoredLine = { ...first };
    delete plan.in_total;
    delete plan.alternative_to;
    expect(lineToForm(plan, "p", "de-CH")).toMatchObject({ in_total: "yes", alternative_to: null });
  });
});

describe("errors", () => {
  it("maps API fields onto form fields", () => {
    expect(documentFieldFor("discount")).toBe("discount_value");
    expect(documentFieldFor("treatment_override")).toBe("treatment");
    expect(documentFieldFor("customer_id")).toBe("customer_id");
    expect(documentFieldFor("lines")).toBe("lines");
    expect(documentFieldFor("lines.3.quantity")).toBe("lines.3.quantity");
    expect(documentFieldFor("lines.3.unit_id")).toBe("lines.3.unit");
    expect(documentFieldFor("lines.3.unknown")).toBeNull();
    expect(documentFieldFor("lines.3.tax_rate_id")).toBe("lines.3.tax");
    expect(documentFieldFor("lines.3.pass_through")).toBe("lines.3.tax");
    expect(documentFieldFor("lines.3.in_total")).toBe("lines.3.in_total");
    expect(documentFieldFor("lines.3.alternative_to")).toBe("lines.3.in_total");
    expect(documentFieldFor("lines.x.quantity")).toBeNull();
    expect(documentFieldFor("type")).toBeNull();
  });

  it("names lines by the number the PDF prints", () => {
    expect(lineLabel(t, "documents.editLine", 3, { description: "Hosting" })).toBe(
      "Position 3 bearbeiten: Hosting",
    );
    expect(lineLabel(t, "documents.editLine", undefined, { description: "Phase 1" })).toBe(
      "Zeile bearbeiten: Phase 1",
    );
    expect(lineLabel(t, "documents.removeLine", 2)).toBe("Position 2 entfernen");
    expect(lineLabel(t, "documents.removeLine", undefined)).toBe("Zeile entfernen");
  });

  it("derives element ids from field paths", () => {
    expect(fieldId("lines.2.unit_price")).toBe("lines-2-unit_price");
    expect(fieldId("subject")).toBe("subject");
  });

  it("lists errors in visual order with line numbers", () => {
    const lineErrors = [] as unknown[];
    lineErrors[0] = { description: { type: "custom", message: "Zu lang" } };
    lineErrors[1] = {
      description: { type: "custom", message: "Bitte ausfüllen." },
      quantity: { type: "custom", message: "Zahl" },
    };
    const errors = {
      subject: { type: "custom", message: "Zu lang" },
      customer_id: { type: "custom", message: "Kunde fehlt" },
      lines: Object.assign(lineErrors, {
        message: "Zu viele",
        root: { type: "custom", message: "Mindestens eine Position" },
      }),
      closing_text: { type: "custom", message: "Zu lang" },
    } as unknown as FieldErrors<DocumentFormValues>;
    // Lines are named by the number the PDF prints; the heading has none.
    const lines = [emptyLine("text"), emptyLine()];
    expect(documentSummaryItems(errors, lines, t)).toEqual([
      { fieldId: "customer_id", message: "Kunde fehlt" },
      { fieldId: "lines", message: "Mindestens eine Position" },
      { fieldId: "lines-0-description", message: "Zeile: Zu lang" },
      { fieldId: "lines-1-description", message: "Position 1: Bitte ausfüllen." },
      { fieldId: "lines-1-quantity", message: "Position 1: Zahl" },
      { fieldId: "subject", message: "Zu lang" },
      { fieldId: "closing_text", message: "Zu lang" },
    ]);
    expect(documentSummaryItems({}, [], t)).toEqual([]);
    expect(
      documentSummaryItems(
        {
          lines: { type: "server", message: "Mindestens eine Position" },
        },
        [],
        t,
      ),
    ).toEqual([{ fieldId: "lines", message: "Mindestens eine Position" }]);
  });
});

describe("rate of VAT in a foreign currency (ADR 0048)", () => {
  it("is sent only when one is typed, and needs its date", () => {
    expect(formToDraft(valid(), "de-DE").vat_conversion).toBeNull();
    const typed = valid({
      vat_rate: "1,083",
      vat_rate_source: "monthly",
      vat_rate_date: "2026-07-15",
    });
    expect(issues(typed)).toEqual({});
    expect(formToDraft(typed, "de-DE").vat_conversion).toEqual({
      rate: "1.083",
      source: "monthly",
      rate_date: "2026-07-15",
    });
    expect(issues(valid({ vat_rate: "1,083" }))).toEqual({ vat_rate_date: "Bitte ausfüllen." });
    expect(issues(valid({ vat_rate: "-1", vat_rate_date: "2026-07-15" }))).toHaveProperty(
      "vat_rate",
    );
  });

  it("edits the document's rate in the user's format", () => {
    const conversion = { rate: "0.88", source: "daily", rate_date: "2026-07-03" } as const;
    expect(rateToForm(conversion, "de-DE")).toEqual({
      vat_rate: "0,88",
      vat_rate_source: "daily",
      vat_rate_date: "2026-07-03",
    });
    expect(documentToForm({ ...DETAIL, vat_conversion: conversion }, "de-DE").vat_rate).toBe(
      "0,88",
    );
    expect(rateToForm(null, "de-DE")).toEqual({
      vat_rate: "",
      vat_rate_source: "monthly",
      vat_rate_date: "",
    });
  });
});

describe("pricesInOtherCurrency", () => {
  const priced = [
    { kind: "text", unit_price: "" },
    { kind: "item", unit_price: "130" },
  ] as const;

  it("asks to check the prices after the currency changed", () => {
    expect(pricesInOtherCurrency(priced, "TRY", "CHF")).toBe(true);
    expect(pricesInOtherCurrency(priced, "CHF", "CHF")).toBe(false);
  });

  it("stays quiet without prices", () => {
    expect(pricesInOtherCurrency([{ kind: "item", unit_price: "" }], "TRY", "CHF")).toBe(false);
    expect(pricesInOtherCurrency([{ kind: "text", unit_price: "5" }], "TRY", "CHF")).toBe(false);
  });
});
