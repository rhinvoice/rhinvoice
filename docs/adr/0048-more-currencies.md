# 0048 – More currencies

- Status: accepted
- Date: 2026-12-04

## Context
Rhinvoice knew two currencies, CHF and EUR, as a fixed enum. A user invoicing businesses in
the UK and the US asked for GBP and USD (#104). The tax rules never depended on the currency:
the treatment follows the customer's country and status, so an export to the US is VAT-free
whether invoiced in CHF or USD. What does depend on it: decimals (JPY has none), payment codes
(QR-bill CHF/EUR, EPC QR EUR only), the e-invoice (EN 16931 allows at most two decimals) and
the VAT of a domestic invoice in a foreign currency, which the VAT return needs in the
national currency.

Sources checked on 2026-12-04: Art. 230 and 91 MwStSystRL (2006/112/EC); § 14 Abs. 4, § 16
Abs. 6 UStG and UStAE 14.5, 16.4 (no German rule on the invoice itself); § 11 Abs. 1 Z 3 lit. f
and § 20 Abs. 6 UStG 1994 (Austria: the VAT in euros on the invoice); Art. 26 MWSTG, Art. 45
MWSTV and ESTV MWST-Info 16 Ziff. 2.4.5 (Switzerland: conversion for the return only); Art. 46
MWSTV FL; EN 16931 BT-5, BT-6, BT-111, BR-53; SIX IG QR-bill 2.4; EPC069-12 v3.1; ISO 4217
list one of 2026-09-17.

## Decision
- **Currencies are ISO codes**, a value object instead of the enum, checked against
  `domain/shared/currency_codes.json`: ISO 4217 list one (SIX), only codes with 0 or 2 minor
  units, without funds, precious metals and the testing codes (148 currencies). No own
  currencies: every real one has an ISO code and the e-invoice needs it. Three-decimal
  currencies (KWD, BHD …) are left out, EN 16931 has two decimals at most. A code never
  leaves the list (a test pins it): issued documents keep their currency for ten years, also
  after ISO withdraws it.
- **The installation offers a list** (`currencies`: code, position, hidden), like the units
  (ADR 0046): CHF and EUR to start with (migration 0031, the company's first), more taken from
  the ISO list, sorted by the user. Everything that names a currency refers to the list by a
  foreign key (company, bank accounts, customers, article prices, documents, reminders), so a
  currency in use cannot be deleted; recurring plans keep theirs in JSON and lock the list
  while they are saved. Removing deletes an unused currency and hides a used one; the
  company's currency stays. Hidden currencies are not chosen anew; records that have one keep
  it, drafts and plans too, and a new draft falls back from a customer's hidden currency to the
  company's.
- **Decimals follow the currency** everywhere amounts are printed, exported or sent (PDF, API
  amounts, exports, history); the calculation already rounded to the currency's minor unit.
  Dunning fees are set per currency, in steps of 0.05 (whole units without cents).
- **VAT in the national currency** (variant 2A): a document keeps an optional rate (rate,
  source, date) for a currency other than its country's. The country profile says whether it is
  required (DE, AT) and which sources the law allows, and in which direction the rates are
  published (1 EUR = x USD for the BMF and the ECB, 1 USD = x CHF for the ESTV). An invoice
  with VAT in a foreign currency is not issued in DE or AT without a rate (issue blocker
  `vat_conversion_missing`). The VAT is converted per rate group and rounded to cents; the PDF
  states it under the totals with the rate, the e-invoice as BT-6 and BT-111. Issuing freezes
  the rate, a cancellation takes the invoice's, a duplicate and a plan take none. Rhinvoice
  fetches no rates: it runs offline, and the books decide which rate applies.
- **Payment codes stay as they are**: QR-bill for CHF and EUR, EPC QR for EUR; other
  currencies print the bank details only. Cash rounding stays CHF only.
- **Articles** keep a price per currency; the form shows the company's currency and adds
  others on demand (variant 3B).

## Consequences
- The API's `Currency` is a string with the 148 codes as enum; `/api/currencies` lists, adds,
  sorts and removes, `/api/currencies/codes` lists the ISO codes. Documents carry
  `vat_conversion` and `converted_vat`, the country profile `vat_conversion`, dunning levels
  `fees` per currency instead of `fee`. No compatibility promise before 1.0.
- Migration 0031 moves a dunning fee of before to CHF and EUR alike. A downgrade stops once a
  record names another currency or the fees of CHF and EUR differ.
- Imports read any offered currency by its ISO code; article price columns stay CHF and EUR.
- The German small-invoice limit (250 EUR) and the Austrian ones keep counting euros only: an
  invoice in another currency never counts as a small one, the conservative reading.
