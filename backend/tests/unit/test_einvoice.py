# ruff: noqa: RUF001 - French and Italian elide with the typographic apostrophe.
"""E-invoices (EN 16931, CII): the business terms of each tax case.

The KoSIT validator judges the same samples against the official rules in
`make einvoice`; these tests pin what the e-invoice says and that its sums
add up like the printed invoice.
"""

import re
from dataclasses import replace
from decimal import Decimal
from xml.etree.ElementTree import Element, fromstring

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from rhinvoice.application.document.einvoice import (
    EInvoiceProblem,
    EInvoiceProfile,
    buyer_reference,
    order_reference,
    problems,
    reference_field,
    reference_note,
    seller_ids,
    vat_id,
    wants_xrechnung,
)
from rhinvoice.application.document.handlers import DraftInput, LineInput
from rhinvoice.application.document.printing import PrintModel
from rhinvoice.domain.company.print_layout import DEFAULT_INFO_BLOCK, InfoField, PrintLayout
from rhinvoice.domain.document.document import FieldValue
from rhinvoice.domain.document.lines import LineKind, PriceMode
from rhinvoice.domain.shared.country import CountryCode
from rhinvoice.domain.shared.errors import InvalidStateError, ValidationError
from rhinvoice.domain.shared.identifier import new_id
from rhinvoice.domain.shared.money import Currency, Money, round_half_up
from rhinvoice.domain.tax.presets import REDUCED, SPECIAL, STANDARD
from rhinvoice.domain.tax.tax_rate import FrozenRate, RateCategory
from rhinvoice.domain.tax.treatment import TaxTreatment
from rhinvoice.domain.tax.vat_number import VatNumber
from rhinvoice.infrastructure.einvoice.cii import CiiWriter
from tests.einvoice_samples import model, samples
from tests.helpers import raises_exactly
from tests.unit.domain import factories

NAMESPACES = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
    "qdt": "urn:un:unece:uncefact:data:standard:QualifiedDataType:100",
}
WRITER = CiiWriter()
SETTLEMENT = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeSettlement"
SUMMATION = f"{SETTLEMENT}/ram:SpecifiedTradeSettlementHeaderMonetarySummation"
SELLER = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeAgreement/ram:SellerTradeParty"
BUYER = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeAgreement/ram:BuyerTradeParty"
LINES = "rsm:SupplyChainTradeTransaction/ram:IncludedSupplyChainTradeLineItem"


def xml(name: str, profile: EInvoiceProfile = EInvoiceProfile.EN16931) -> Element:
    printed = model(samples()[name])
    assert problems(printed, profile) == ()
    content = WRITER.xml(printed, profile)
    assert content.startswith(b"<?xml version='1.0' encoding='utf-8'?>")
    return fromstring(content)  # noqa: S314 - our own output


def text(root: Element, path: str) -> str:
    found = root.find(path, NAMESPACES)
    assert found is not None, path
    return found.text or ""


def texts(root: Element, path: str) -> list[str]:
    return [element.text or "" for element in root.findall(path, NAMESPACES)]


def amount(root: Element, path: str) -> Decimal:
    return Decimal(text(root, path))


def amounts(root: Element, path: str) -> list[Decimal]:
    return [Decimal(value) for value in texts(root, path)]


def absent(root: Element, path: str) -> bool:
    return root.find(path, NAMESPACES) is None


def check_sums(root: Element) -> None:
    """Check the sums of EN 16931 (BR-CO-10 to BR-CO-16), here exactly."""
    line_total = amount(root, f"{SUMMATION}/ram:LineTotalAmount")
    nets = amounts(
        root,
        f"{LINES}/ram:SpecifiedLineTradeSettlement/"
        "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount",
    )
    assert sum(nets) == line_total
    allowances = sum(
        amounts(root, f"{SETTLEMENT}/ram:SpecifiedTradeAllowanceCharge/ram:ActualAmount"),
        Decimal(0),
    )
    allowance_total = (
        Decimal(0)
        if absent(root, f"{SUMMATION}/ram:AllowanceTotalAmount")
        else amount(root, f"{SUMMATION}/ram:AllowanceTotalAmount")
    )
    assert allowances == allowance_total
    basis = amount(root, f"{SUMMATION}/ram:TaxBasisTotalAmount")
    assert line_total - allowance_total == basis
    assert sum(amounts(root, f"{SETTLEMENT}/ram:ApplicableTradeTax/ram:BasisAmount")) == basis
    tax = amount(root, f"{SUMMATION}/ram:TaxTotalAmount")
    assert sum(amounts(root, f"{SETTLEMENT}/ram:ApplicableTradeTax/ram:CalculatedAmount")) == tax
    grand = amount(root, f"{SUMMATION}/ram:GrandTotalAmount")
    assert basis + tax == grand
    rounding = (
        Decimal(0)
        if absent(root, f"{SUMMATION}/ram:RoundingAmount")
        else amount(root, f"{SUMMATION}/ram:RoundingAmount")
    )
    assert grand + rounding == amount(root, f"{SUMMATION}/ram:DuePayableAmount")


@pytest.mark.parametrize("name", list(samples()))
def test_every_sample_adds_up(name: str) -> None:
    root = xml(name)
    check_sums(root)
    # Validators compare numbers as written: no zero carries a sign.
    signed_zero = re.compile(r"-0(\.0+)?")
    assert not [e.text for e in root.iter() if signed_zero.fullmatch((e.text or "").strip())]


def test_a_swiss_invoice() -> None:
    root = xml("ch-domestic")
    guideline = "rsm:ExchangedDocumentContext/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID"
    assert text(root, guideline) == "urn:cen.eu:en16931:2017"
    assert absent(
        root, "rsm:ExchangedDocumentContext/ram:BusinessProcessSpecifiedDocumentContextParameter"
    )
    assert text(root, "rsm:ExchangedDocument/ram:ID") == "R20260001"
    assert text(root, "rsm:ExchangedDocument/ram:TypeCode") == "380"
    assert text(root, "rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString") == "20260302"
    assert texts(root, "rsm:ExchangedDocument/ram:IncludedNote/ram:Content") == ["Projekt Beispiel"]
    # The positions as printed: the heading is no position.
    assert texts(root, f"{LINES}/ram:AssociatedDocumentLineDocument/ram:LineID") == ["1", "2", "3"]
    assert texts(root, f"{LINES}/ram:SpecifiedTradeProduct/ram:Name") == [
        "Beratung",
        "Lizenz",
        "Fachbuch",
    ]
    assert texts(root, f"{LINES}/ram:SpecifiedTradeProduct/ram:Description") == ["Workshop vor Ort"]
    quantities = root.findall(
        f"{LINES}/ram:SpecifiedLineTradeDelivery/ram:BilledQuantity", NAMESPACES
    )
    assert [(item.text, item.get("unitCode")) for item in quantities] == [
        ("12.5", "HUR"),
        ("3", "C62"),
        ("2", "C62"),
    ]
    prices = (
        f"{LINES}/ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount"
    )
    assert texts(root, prices) == ["150", "99.9", "38.5"]
    line_settlement = f"{LINES}/ram:SpecifiedLineTradeSettlement"
    assert texts(root, f"{line_settlement}/ram:ApplicableTradeTax/ram:RateApplicablePercent") == [
        "8.1",
        "8.1",
        "2.6",
    ]
    # 3 x 99.90 less 10 %.
    discount = f"{line_settlement}/ram:SpecifiedTradeAllowanceCharge"
    assert texts(root, f"{discount}/ram:ActualAmount") == ["29.97"]
    assert texts(root, f"{discount}/ram:ReasonCode") == ["95"]
    assert texts(root, f"{discount}/ram:ChargeIndicator/udt:Indicator") == ["false"]


def test_the_parties_of_a_swiss_invoice() -> None:
    root = xml("ch-domestic")
    agreement = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeAgreement"
    assert text(root, f"{agreement}/ram:BuyerReference") == "PO-4711"
    # The invoice's reference already is BT-10; it is not repeated as the order (BT-13).
    assert absent(root, f"{agreement}/ram:BuyerOrderReferencedDocument")
    assert text(root, f"{SELLER}/ram:Name") == "Muster Werkstatt GmbH"
    assert text(root, f"{SELLER}/ram:Description") == "Handelsregister des Kantons Zürich"
    legal = root.find(f"{SELLER}/ram:SpecifiedLegalOrganization/ram:ID", NAMESPACES)
    assert legal is not None
    assert (legal.text, legal.get("schemeID")) == ("CHE123456788", "0183")
    contact = f"{SELLER}/ram:DefinedTradeContact"
    assert text(root, f"{contact}/ram:PersonName") == "Muster Werkstatt GmbH"
    assert text(root, f"{contact}/ram:TelephoneUniversalCommunication/ram:CompleteNumber") == (
        "+41 71 123 45 67"
    )
    assert text(root, f"{contact}/ram:EmailURIUniversalCommunication/ram:URIID") == (
        "info@muster-werkstatt.example"
    )
    address = f"{SELLER}/ram:PostalTradeAddress"
    assert [
        text(root, f"{address}/ram:{part}")
        for part in ("PostcodeCode", "LineOne", "CityName", "CountryID")
    ] == ["8001", "Bahnhofstrasse 1", "Zürich", "CH"]
    endpoint = root.find(f"{SELLER}/ram:URIUniversalCommunication/ram:URIID", NAMESPACES)
    assert endpoint is not None
    assert (endpoint.text, endpoint.get("schemeID")) == ("info@muster-werkstatt.example", "EM")
    registration = root.findall(f"{SELLER}/ram:SpecifiedTaxRegistration/ram:ID", NAMESPACES)
    assert [(item.text, item.get("schemeID")) for item in registration] == [
        ("CHE123456788MWST", "VA")
    ]
    assert text(root, f"{BUYER}/ram:Name") == "Beispiel AG"
    assert absent(root, f"{BUYER}/ram:SpecifiedTaxRegistration")
    assert absent(root, f"{BUYER}/ram:URIUniversalCommunication")
    assert absent(root, f"{BUYER}/ram:DefinedTradeContact")


def test_the_settlement_of_a_swiss_invoice() -> None:
    root = xml("ch-domestic")
    # The service period, delivered at its end.
    delivery = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeDelivery"
    event = f"{delivery}/ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime"
    assert text(root, f"{event}/udt:DateTimeString") == "20260228"
    period = f"{SETTLEMENT}/ram:BillingSpecifiedPeriod"
    assert text(root, f"{period}/ram:StartDateTime/udt:DateTimeString") == "20260201"
    assert text(root, f"{period}/ram:EndDateTime/udt:DateTimeString") == "20260228"

    # Paid to the QR-IBAN with the QR reference of the payment part.
    assert text(root, f"{SETTLEMENT}/ram:PaymentReference") == "000000000000002026202600017"
    assert text(root, f"{SETTLEMENT}/ram:InvoiceCurrencyCode") == "CHF"
    means = f"{SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans"
    assert text(root, f"{means}/ram:TypeCode") == "30"
    assert text(root, f"{means}/ram:PayeePartyCreditorFinancialAccount/ram:IBANID") == (
        factories.CH_QR_IBAN
    )
    assert text(root, f"{means}/ram:PayeePartyCreditorFinancialAccount/ram:AccountName") == (
        "Muster GmbH"
    )
    assert absent(root, f"{means}/ram:PayeeSpecifiedCreditorFinancialInstitution")
    terms = f"{SETTLEMENT}/ram:SpecifiedTradePaymentTerms"
    assert text(root, f"{terms}/ram:DueDateDateTime/udt:DateTimeString") == "20260401"
    assert absent(root, f"{terms}/ram:Description")

    # Per rate: the document discount of 2.5 % and the tax.
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["S", "S"]
    assert texts(root, f"{taxes}/ram:RateApplicablePercent") == ["8.1", "2.6"]
    assert texts(root, f"{taxes}/ram:BasisAmount") == ["2091.11", "75.07"]
    assert texts(root, f"{taxes}/ram:CalculatedAmount") == ["169.38", "1.95"]
    assert absent(root, f"{taxes}/ram:ExemptionReason")
    allowance = f"{SETTLEMENT}/ram:SpecifiedTradeAllowanceCharge"
    assert texts(root, f"{allowance}/ram:ActualAmount") == ["53.62", "1.93"]
    assert texts(root, f"{allowance}/ram:Reason") == ["Rabatt", "Rabatt"]
    assert texts(root, f"{allowance}/ram:CategoryTradeTax/ram:RateApplicablePercent") == [
        "8.1",
        "2.6",
    ]
    # The Swiss 5-centime rounding.
    assert amount(root, f"{SUMMATION}/ram:RoundingAmount") == Decimal("-0.01")
    assert amount(root, f"{SUMMATION}/ram:DuePayableAmount") == Decimal("2337.50")
    currency = root.find(f"{SUMMATION}/ram:TaxTotalAmount", NAMESPACES)
    assert currency is not None
    assert currency.get("currencyID") == "CHF"


def test_a_cancellation_is_a_credit_note() -> None:
    root = xml("ch-domestic-cancellation")
    assert text(root, "rsm:ExchangedDocument/ram:TypeCode") == "381"
    assert text(root, "rsm:ExchangedDocument/ram:ID") == "S20260001"
    quantities = texts(root, f"{LINES}/ram:SpecifiedLineTradeDelivery/ram:BilledQuantity")
    assert quantities == ["12.5", "3"]
    reference = f"{SETTLEMENT}/ram:InvoiceReferencedDocument"
    assert text(root, f"{reference}/ram:IssuerAssignedID") == "R20260001"
    assert text(root, f"{reference}/ram:FormattedIssueDateTime/qdt:DateTimeString") == "20260302"
    # No payment asked for: the terms name the cancelled invoice.
    assert absent(root, f"{SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans")
    assert absent(root, f"{SETTLEMENT}/ram:PaymentReference")
    terms = f"{SETTLEMENT}/ram:SpecifiedTradePaymentTerms"
    assert text(root, f"{terms}/ram:Description") == "Storniert die Rechnung R20260001"
    assert absent(root, f"{terms}/ram:DueDateDateTime")
    assert amount(root, f"{SUMMATION}/ram:DuePayableAmount") > 0


def test_an_export_from_switzerland() -> None:
    root = xml("ch-export")
    assert text(root, f"{SETTLEMENT}/ram:InvoiceCurrencyCode") == "EUR"
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["G"]
    assert texts(root, f"{taxes}/ram:RateApplicablePercent") == ["0"]
    assert texts(root, f"{taxes}/ram:ExemptionReasonCode") == ["VATEX-EU-G"]
    assert text(root, f"{taxes}/ram:ExemptionReason") == (
        "Ort der Leistung im Ausland, nicht der MWST unterstellt."
    )
    means = f"{SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans"
    assert text(root, f"{means}/ram:TypeCode") == "58"
    assert text(root, f"{means}/ram:PayeeSpecifiedCreditorFinancialInstitution/ram:BICID") == (
        "COBADEFFXXX"
    )
    # No QR-bill abroad: the invoice number is the reference.
    assert text(root, f"{SETTLEMENT}/ram:PaymentReference") == "R20260001"
    assert absent(root, f"{BUYER}/ram:SpecifiedTaxRegistration")


def test_reverse_charge_from_switzerland() -> None:
    root = xml("ch-reverse-charge")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["AE"]
    assert texts(root, f"{BUYER}/ram:SpecifiedTaxRegistration/ram:ID") == ["DE987654321"]


def test_a_swiss_small_business_is_outside_vat() -> None:
    root = xml("ch-small-business")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["O"]
    assert absent(root, f"{taxes}/ram:RateApplicablePercent")
    assert texts(root, f"{taxes}/ram:ExemptionReasonCode") == ["VATEX-EU-O"]
    line_tax = f"{LINES}/ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax"
    assert texts(root, f"{line_tax}/ram:CategoryCode") == ["O"]
    assert absent(root, f"{line_tax}/ram:RateApplicablePercent")
    # The UID identifies the business; it is no VAT number.
    assert absent(root, f"{SELLER}/ram:SpecifiedTaxRegistration")
    assert text(root, f"{SELLER}/ram:SpecifiedLegalOrganization/ram:ID") == "CHE123456788"
    assert absent(root, f"{SELLER}/ram:Description")
    assert absent(root, f"{SELLER}/ram:DefinedTradeContact")


def test_gross_prices_become_net_amounts() -> None:
    root = xml("de-domestic-gross")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:RateApplicablePercent") == ["19", "7"]
    prices = (
        f"{LINES}/ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount"
    )
    # 150 / 1.19, 99.90 / 1.19, 38.50 / 1.07, 100 / 1.19 to four places.
    assert texts(root, prices) == ["126.0504", "83.9496", "35.9813", "84.0336"]
    quantities = texts(root, f"{LINES}/ram:SpecifiedLineTradeDelivery/ram:BilledQuantity")
    assert quantities == ["12.5", "3", "2", "-1"]
    nets = amounts(
        root,
        f"{LINES}/ram:SpecifiedLineTradeSettlement/"
        "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount",
    )
    assert nets == [Decimal("1575.63"), Decimal("226.66"), Decimal("71.96"), Decimal("-84.03")]
    allowance = f"{LINES}/ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeAllowanceCharge"
    # 3 x 83.9496 = 251.85, less the net of the discounted line.
    assert amounts(root, f"{allowance}/ram:ActualAmount") == [Decimal("25.19")]
    delivery = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeDelivery"
    event = f"{delivery}/ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime"
    assert text(root, f"{event}/udt:DateTimeString") == "20260227"
    assert texts(root, f"{BUYER}/ram:Name") == ["Erika Mustermann"]
    assert text(root, f"{BUYER}/ram:URIUniversalCommunication/ram:URIID") == "erika@example.com"
    printed = model(samples()["de-domestic-gross"])
    assert amount(root, f"{SUMMATION}/ram:DuePayableAmount") == printed.view.totals.total.amount


def test_reverse_charge() -> None:
    root = xml("de-reverse-charge")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["AE"]
    assert texts(root, f"{taxes}/ram:RateApplicablePercent") == ["0"]
    assert texts(root, f"{taxes}/ram:CalculatedAmount") == ["0.00"]
    assert texts(root, f"{taxes}/ram:ExemptionReasonCode") == ["VATEX-EU-AE"]
    registration = root.findall(f"{SELLER}/ram:SpecifiedTaxRegistration/ram:ID", NAMESPACES)
    assert [(item.text, item.get("schemeID")) for item in registration] == [
        ("DE123456789", "VA"),
        ("27/123/45678", "FC"),
    ]
    legal = root.find(f"{SELLER}/ram:SpecifiedLegalOrganization/ram:ID", NAMESPACES)
    assert legal is not None
    assert (legal.text, legal.get("schemeID")) == (
        "HRB 123456, Amtsgericht Berlin-Charlottenburg",
        None,
    )
    assert texts(root, f"{BUYER}/ram:SpecifiedTaxRegistration/ram:ID") == ["ATU12345675"]


DELIVERY = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeDelivery"


def test_an_intra_community_supply() -> None:
    root = xml("de-intra-community")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["AE", "K"]
    assert texts(root, f"{taxes}/ram:ExemptionReasonCode") == ["VATEX-EU-AE", "VATEX-EU-IC"]
    assert texts(root, f"{taxes}/ram:ExemptionReason") == [
        "Steuerschuldnerschaft des Leistungsempfängers.",
        "Steuerfreie innergemeinschaftliche Lieferung (§ 4 Nr. 1 Buchst. b i. V. m. § 6a UStG).",
    ]
    line_tax = f"{LINES}/ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax"
    assert texts(root, f"{line_tax}/ram:CategoryCode") == ["AE", "K", "K"]
    # The goods go to the delivery address in Linz (BR-IC-12), the invoice to Vienna.
    ship_to = f"{DELIVERY}/ram:ShipToTradeParty"
    assert text(root, f"{ship_to}/ram:Name") == "Kunde Österreich GmbH"
    assert text(root, f"{ship_to}/ram:PostalTradeAddress/ram:CityName") == "Linz"
    assert text(root, f"{ship_to}/ram:PostalTradeAddress/ram:CountryID") == "AT"
    assert texts(root, f"{BUYER}/ram:SpecifiedTaxRegistration/ram:ID") == ["ATU12345675"]


def test_a_cancelled_intra_community_supply_ships_to_the_customer() -> None:
    root = xml("de-intra-community-cancellation")
    assert text(root, "rsm:ExchangedDocument/ram:TypeCode") == "381"
    # No VAT on a credit note is 0.00, not -0.00 (Mustang: BR-CO-14).
    assert text(root, f"{SUMMATION}/ram:TaxTotalAmount") == "0.00"
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["K"]
    address = f"{DELIVERY}/ram:ShipToTradeParty/ram:PostalTradeAddress"
    assert text(root, f"{address}/ram:CityName") == "Wien"


def test_goods_leaving_the_vat_area_are_exports() -> None:
    austrian = xml("at-goods-export")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(austrian, f"{taxes}/ram:CategoryCode") == ["S", "G"]
    assert texts(austrian, f"{taxes}/ram:RateApplicablePercent") == ["20", "0"]
    assert texts(austrian, f"{taxes}/ram:ExemptionReason") == [
        "Steuerfreie Ausfuhrlieferung (§ 6 Abs. 1 Z 1 i. V. m. § 7 UStG).",
    ]
    assert absent(austrian, f"{DELIVERY}/ram:ShipToTradeParty")
    swiss = xml("ch-goods-export")
    assert texts(swiss, f"{taxes}/ram:CategoryCode") == ["AE", "G"]
    assert texts(swiss, f"{taxes}/ram:ExemptionReason")[1] == (
        "Steuerbefreite Ausfuhrlieferung (Art. 23 Abs. 2 Ziff. 1 MWSTG)."
    )


def test_french_and_italian_invoices_give_their_notices_as_exemption_reasons() -> None:
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    french = xml("ch-export-french")
    assert texts(french, f"{taxes}/ram:CategoryCode") == ["G"]
    assert texts(french, f"{taxes}/ram:ExemptionReason") == [
        (
            "Prestation de services non soumise à la TVA (lieu de la prestation de services"
            " à l’étranger)."
            " Livraison à l’exportation exonérée de l’impôt (art. 23, al. 2, ch. 1, LTVA)."
        ),
    ]
    italian = xml("de-intra-community-italian")
    assert texts(italian, f"{taxes}/ram:CategoryCode") == ["AE", "K"]
    assert texts(italian, f"{taxes}/ram:ExemptionReason") == [
        "Inversione contabile.",
        "Cessione intracomunitaria esente (§ 4 Nr. 1 Buchst. b i. V. m. § 6a UStG).",
    ]


def test_a_service_and_a_goods_export_share_the_category() -> None:
    printed = model(samples()["ch-goods-export"])
    content = printed.view.document.content
    # Services exported too: one G group naming both notices.
    services = replace(
        printed.view,
        notices=(
            (TaxTreatment.EXPORT, "Ort der Leistung im Ausland."),
            (TaxTreatment.GOODS_EXPORT, "Ausfuhrlieferung."),
        ),
    )
    assert content.goods_treatment is TaxTreatment.GOODS_EXPORT
    root = fromstring(WRITER.xml(replace(printed, view=services), EInvoiceProfile.EN16931))  # noqa: S314
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:ExemptionReason")[1] == (
        "Ort der Leistung im Ausland. Ausfuhrlieferung."
    )


def test_a_german_small_business_is_exempt() -> None:
    root = xml("de-small-business")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["E"]
    assert "§ 19" in text(root, f"{taxes}/ram:ExemptionReason")
    assert absent(root, f"{taxes}/ram:ExemptionReasonCode")
    assert texts(root, f"{SELLER}/ram:SpecifiedTaxRegistration/ram:ID") == ["27/123/45678"]


def test_xrechnung_for_an_authority() -> None:
    root = xml("de-authority", EInvoiceProfile.XRECHNUNG)
    context = "rsm:ExchangedDocumentContext"
    assert text(root, f"{context}/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID") == (
        "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
    )
    assert text(root, f"{context}/ram:BusinessProcessSpecifiedDocumentContextParameter/ram:ID") == (
        "urn:fdc:peppol.eu:2017:poacc:billing:01.0"
    )
    agreement = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeAgreement"
    assert text(root, f"{agreement}/ram:BuyerReference") == "04011000-12345-34"
    # The invoice's own reference stays, as the buyer's order (BT-13).
    assert text(root, f"{agreement}/ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID") == (
        "Bestellung 17"
    )
    contact = f"{BUYER}/ram:DefinedTradeContact"
    assert text(root, f"{contact}/ram:PersonName") == "Frau Beispiel"
    # One contact point only (CII-SR-466): the person, the department stays on the PDF.
    assert absent(root, f"{contact}/ram:DepartmentName")


def test_a_department_without_a_contact_person() -> None:
    printed = model(samples()["de-authority"])
    assert printed.recipient is not None
    recipient = replace(printed.recipient, contact_person="")
    root = fromstring(WRITER.xml(replace(printed, recipient=recipient), EInvoiceProfile.XRECHNUNG))  # noqa: S314
    contact = f"{BUYER}/ram:DefinedTradeContact"
    assert absent(root, f"{contact}/ram:PersonName")
    assert text(root, f"{contact}/ram:DepartmentName") == "Bauamt"


def test_austrian_rates() -> None:
    root = xml("at-domestic")
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:RateApplicablePercent") == ["20", "10"]


def test_exempt_lines_of_a_taxed_invoice_name_a_reason() -> None:
    sample = samples()["ch-domestic"]
    printed = model(sample)
    view = replace(printed.view, notices=((TaxTreatment.DOMESTIC, ""),))
    totals = view.totals
    group = replace(
        totals.groups[1],
        vat_code=type(totals.groups[1].vat_code)("E"),
        rate=Decimal(0),
        tax=type(totals.groups[1].tax)(Decimal(0), totals.currency),
    )
    lines = tuple(
        replace(line, vat_code=group.vat_code, tax_rate=Decimal(0))
        if line.tax_rate == Decimal("2.6")
        else line
        for line in totals.lines
    )
    exempt = replace(
        printed,
        view=replace(view, totals=replace(totals, groups=(totals.groups[0], group), lines=lines)),
    )
    root = fromstring(WRITER.xml(exempt, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:ExemptionReason") == ["Steuerbefreite Leistung"]


def test_exempt_rates_name_their_reasons() -> None:
    """ADR 0044: BT-120 of exempt lines is the reason of their rate, each once."""
    printed = model(samples()["de-mixed"])
    view = printed.view
    assert [rate.category for rate in view.rates] == [
        RateCategory.STANDARD,
        RateCategory.ZERO,
        RateCategory.EXEMPT,
    ]
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    root = fromstring(WRITER.xml(printed, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["S", "Z", "E"]
    assert texts(root, f"{taxes}/ram:ExemptionReason") == ["Steuerbefreite Leistung"]
    teaching = FrozenRate(
        id=new_id(),
        name="Unterricht",
        category=RateCategory.EXEMPT,
        exemption_reason="Steuerfrei nach § 4 Nr. 21 UStG",
    )
    own = replace(view.rates[2], exemption_reason="Steuerfrei nach § 4 Nr. 14 UStG")
    rates = (view.rates[0], own, teaching, own)
    reasons = replace(printed, view=replace(view, rates=rates))
    root = fromstring(WRITER.xml(reasons, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    assert texts(root, f"{taxes}/ram:ExemptionReason") == [
        "Steuerfrei nach § 4 Nr. 14 UStG Steuerfrei nach § 4 Nr. 21 UStG"
    ]
    # Documents issued before kept no rates: the reason of before.
    older = replace(printed, view=replace(view, rates=()))
    root = fromstring(WRITER.xml(older, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    assert texts(root, f"{taxes}/ram:ExemptionReason") == ["Steuerbefreite Leistung"]


def test_average_rates_of_farmers() -> None:
    """§ 24 UStG: the average rates are taxed rates (S); 19 % of two rates is one breakdown."""
    root = xml("de-average-rates")
    check_sums(root)
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["S", "S", "S"]
    assert texts(root, f"{taxes}/ram:RateApplicablePercent") == ["7.8", "5.5", "19"]
    printed = model(samples()["de-average-rates"])
    assert printed.view.rate_notices == ("Besteuerung nach Durchschnittssätzen (§ 24 UStG)",)
    # The grain is sold by the Doppelzentner of the catalogue: DTN (ADR 0046).
    quantities = root.findall(
        f"{LINES}/ram:SpecifiedLineTradeDelivery/ram:BilledQuantity", NAMESPACES
    )
    assert [(item.text, item.get("unitCode")) for item in quantities] == [
        ("0.4", "DTN"),
        ("6", "C62"),
        ("12", "C62"),
        ("12.5", "HUR"),
    ]


def found(
    printed: PrintModel, profile: EInvoiceProfile = EInvoiceProfile.EN16931
) -> set[EInvoiceProblem]:
    return set(problems(printed, profile))


def test_what_keeps_an_invoice_from_being_an_e_invoice() -> None:
    reverse = model(samples()["de-reverse-charge"])
    nameless = replace(
        reverse,
        company=replace(reverse.company, vat_number=None, commercial_register=" "),
        recipient=replace(reverse.recipient, vat_number=None) if reverse.recipient else None,
    )
    assert found(nameless) == {
        EInvoiceProblem.SELLER_ID_MISSING,
        EInvoiceProblem.SELLER_VAT_ID_MISSING,
        EInvoiceProblem.BUYER_VAT_ID_MISSING,
    }
    domestic = model(samples()["at-domestic"])
    untaxed = replace(domestic, company=replace(domestic.company, vat_number=None, tax_number=" "))
    assert found(untaxed) == {
        EInvoiceProblem.SELLER_ID_MISSING,
        EInvoiceProblem.SELLER_TAX_ID_MISSING,
    }
    # A tax number is enough for a domestic invoice, with a register entry to identify the seller.
    numbered = replace(
        domestic,
        company=replace(
            domestic.company, vat_number=None, tax_number="123/456", commercial_register="FN 1a"
        ),
    )
    assert found(numbered) == set()
    # Reverse charge needs a buyer VAT number with country prefix (BR-AE-02).
    assert reverse.recipient is not None
    prefixless = replace(reverse.recipient, vat_number=VatNumber("12345675"))
    assert found(replace(reverse, recipient=prefixless)) == {EInvoiceProblem.BUYER_VAT_ID_MISSING}
    # So does an intra-Community supply, and the seller's VAT ID (BR-IC-02).
    goods = model(samples()["de-intra-community-cancellation"])
    assert goods.recipient is not None
    assert found(
        replace(
            goods,
            company=replace(goods.company, vat_number=None),
            recipient=replace(goods.recipient, vat_number=VatNumber("12345675")),
        )
    ) == {EInvoiceProblem.SELLER_VAT_ID_MISSING, EInvoiceProblem.BUYER_VAT_ID_MISSING}


def test_what_xrechnung_asks_for_beyond_en_16931() -> None:
    printed = model(samples()["ch-domestic"])
    assert found(printed, EInvoiceProfile.XRECHNUNG) == {EInvoiceProblem.BUYER_EMAIL_MISSING}
    document = printed.view.document
    bare = replace(
        printed,
        view=replace(
            printed.view,
            document=replace(document, content=replace(document.content, reference=" ")),
        ),
        company=replace(printed.company, email=None, phone=" "),
        bank_account=None,
    )
    assert found(bare, EInvoiceProfile.XRECHNUNG) == {
        EInvoiceProblem.BUYER_REFERENCE_MISSING,
        EInvoiceProblem.SELLER_EMAIL_MISSING,
        EInvoiceProblem.SELLER_PHONE_MISSING,
        EInvoiceProblem.BUYER_EMAIL_MISSING,
        EInvoiceProblem.BANK_ACCOUNT_MISSING,
    }
    assert found(bare) == set()
    # Credit notes need payment instructions as well (BR-DE-1).
    cancellation = model(samples()["ch-domestic-cancellation"])
    assert EInvoiceProblem.BANK_ACCOUNT_MISSING in found(
        replace(cancellation, cancelled_account=None), EInvoiceProfile.XRECHNUNG
    )


def with_reference(printed: PrintModel, reference: str) -> PrintModel:
    document = printed.view.document
    content = replace(document.content, reference=reference)
    return replace(printed, view=replace(printed.view, document=replace(document, content=content)))


def without_reference(printed: PrintModel) -> PrintModel:
    return with_reference(printed, " ")


def test_the_buyer_reference_of_a_german_customer_wins() -> None:
    authority = model(samples()["de-authority"])
    # The customer's Leitweg-ID, not the order number of the invoice.
    assert authority.view.document.content.reference == "Bestellung 17"
    assert buyer_reference(authority) == "04011000-12345-34"
    # The invoice's reference does not get lost: it is the buyer's order reference (BT-13).
    assert order_reference(authority) == "Bestellung 17"
    assert order_reference(without_reference(authority)) is None
    # The same text is not written twice.
    assert order_reference(with_reference(authority, " 04011000-12345-34 ")) is None
    # Without the invoice's reference nothing is missing.
    assert found(without_reference(authority), EInvoiceProfile.XRECHNUNG) == set()
    # Without the customer's, the invoice's reference is the buyer reference.
    assert authority.recipient is not None
    plain = replace(authority, recipient=replace(authority.recipient, buyer_reference=""))
    assert buyer_reference(plain) == "Bestellung 17"
    assert order_reference(plain) is None
    assert buyer_reference(without_reference(plain)) is None
    assert found(without_reference(plain), EInvoiceProfile.XRECHNUNG) == {
        EInvoiceProblem.BUYER_REFERENCE_MISSING
    }


def test_the_buyer_reference_of_other_customers_is_the_invoices() -> None:
    """The field is only shown for German customers; a kept value elsewhere does nothing."""
    swiss = model(samples()["ch-domestic"])
    assert swiss.recipient is not None
    kept = replace(swiss, recipient=replace(swiss.recipient, buyer_reference="991-33333TEST-33"))
    assert buyer_reference(kept) == "PO-4711"
    assert order_reference(kept) is None
    assert EInvoiceProblem.BUYER_REFERENCE_MISSING in found(
        without_reference(kept), EInvoiceProfile.XRECHNUNG
    )


AGREEMENT = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeAgreement"


@pytest.mark.parametrize("profile", list(EInvoiceProfile))
def test_reference_fields_go_into_their_business_terms(profile: EInvoiceProfile) -> None:
    root = xml("de-authority-references", profile)
    assert text(root, f"{AGREEMENT}/ram:BuyerReference") == "04011000-12345-34"
    assert text(root, f"{AGREEMENT}/ram:SpecifiedProcuringProject/ram:ID") == "Neubau Schule Nord"
    assert text(root, f"{AGREEMENT}/ram:SpecifiedProcuringProject/ram:Name") == (
        "Project reference"
    )
    assert text(root, f"{AGREEMENT}/ram:ContractReferencedDocument/ram:IssuerAssignedID") == (
        "RV-2026-07"
    )
    assert text(root, f"{AGREEMENT}/ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID") == (
        "PO-2026-001"
    )
    assert text(root, f"{AGREEMENT}/ram:SellerOrderReferencedDocument/ram:IssuerAssignedID") == (
        "AB-4410"
    )
    assert text(root, f"{DELIVERY}/ram:DespatchAdviceReferencedDocument/ram:IssuerAssignedID") == (
        "LS-88213"
    )
    additional = [
        (text(element, "ram:IssuerAssignedID"), text(element, "ram:TypeCode"))
        for element in root.findall(f"{AGREEMENT}/ram:AdditionalReferencedDocument", NAMESPACES)
    ]
    assert additional == [("Vergabe 2026/17 Los 2", "50"), ("Zähler 7781-22", "130")]
    assert text(root, f"{SETTLEMENT}/ram:ReceivableSpecifiedTradeAccountingAccount/ram:ID") == (
        "KST-100"
    )
    # The reference has no business term left: it stays in the notes.
    assert texts(root, "rsm:ExchangedDocument/ram:IncludedNote/ram:Content")[-1] == (
        "Ihre Referenz: Schreiben vom 3. November"
    )
    # The CII schema's order: the references after the parties, the project last.
    agreement = root.find(AGREEMENT, NAMESPACES)
    assert agreement is not None
    names = [child.tag.split("}")[1] for child in agreement]
    assert names[-6:] == [
        "SellerOrderReferencedDocument",
        "BuyerOrderReferencedDocument",
        "ContractReferencedDocument",
        "AdditionalReferencedDocument",
        "AdditionalReferencedDocument",
        "SpecifiedProcuringProject",
    ]


def with_layout(printed: PrintModel, layout: PrintLayout) -> PrintModel:
    return replace(printed, layout=layout)


def test_only_fields_the_layout_lists_go_into_the_e_invoice() -> None:
    printed = model(samples()["de-authority-references"])
    assert reference_field(printed, InfoField.CONTRACT) == "RV-2026-07"
    plain = with_layout(printed, PrintLayout(info_block=DEFAULT_INFO_BLOCK))
    assert all(reference_field(plain, field) is None for field in InfoField)
    # Without the purchase order field, the reference is BT-13 again and needs no note.
    assert order_reference(plain) == "Schreiben vom 3. November"
    assert reference_note(plain) is None
    root = fromstring(WRITER.xml(plain, EInvoiceProfile.XRECHNUNG))  # noqa: S314 - our own output
    assert root.find(f"{AGREEMENT}/ram:SpecifiedProcuringProject", NAMESPACES) is None
    assert (
        root.find(f"{SETTLEMENT}/ram:ReceivableSpecifiedTradeAccountingAccount", NAMESPACES) is None
    )


def test_the_purchase_order_field_takes_bt_13() -> None:
    printed = model(samples()["de-authority-references"])
    assert order_reference(printed) == "PO-2026-001"
    assert reference_note(printed) == "Schreiben vom 3. November"
    # A reference that is the Leitweg-ID, or none, needs no note.
    assert reference_note(with_reference(printed, "04011000-12345-34")) is None
    assert reference_note(without_reference(printed)) is None
    # An empty field is no value.
    document = printed.view.document
    content = replace(document.content, fields=(FieldValue("project", ""),))
    emptied = replace(
        printed, view=replace(printed.view, document=replace(document, content=content))
    )
    assert reference_field(emptied, InfoField.PROJECT) is None
    assert order_reference(emptied) == "Schreiben vom 3. November"


def test_only_german_customers_want_an_xrechnung() -> None:
    assert wants_xrechnung(factories.customer(address=factories.address(country=CountryCode("DE"))))
    for country in ("CH", "LI", "AT", "FR"):
        customer = factories.customer(address=factories.address(country=CountryCode(country)))
        assert not wants_xrechnung(customer)


def test_an_e_invoice_needs_a_customer() -> None:
    printed = replace(model(samples()["ch-domestic"]), recipient=None)
    with raises_exactly(InvalidStateError, "an e-invoice needs a customer"):
        problems(printed, EInvoiceProfile.EN16931)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("CHE-123.456.788 MWST", "CHE123456788MWST"),
        ("DE 123 456 789", "DE123456789"),
        ("atu12345675", "ATU12345675"),
        ("12345", None),
    ],
)
def test_vat_ids(raw: str, expected: str | None) -> None:
    assert vat_id(raw) == expected


def test_the_identifiers_of_the_seller() -> None:
    swiss = seller_ids(factories.company(commercial_register="CH-020.3.012.345-6"))
    assert (
        swiss.vat_id,
        swiss.tax_number,
        swiss.legal_id,
        swiss.legal_scheme,
        swiss.legal_info,
    ) == (
        "CHE123456788MWST",
        None,
        "CHE123456788",
        "0183",
        "CH-020.3.012.345-6",
    )
    # A VAT number without country prefix is a tax registration (BT-32).
    liechtenstein = seller_ids(factories.company(vat_number=VatNumber("54321")))
    assert (liechtenstein.vat_id, liechtenstein.tax_number, liechtenstein.legal_id) == (
        None,
        "54321",
        None,
    )
    # Registered for VAT: the UID is the MWST number, also without the suffix.
    typed = seller_ids(factories.company(vat_number=VatNumber.parse("CHE-123.456.788")))
    assert (typed.vat_id, typed.legal_id) == ("CHE123456788", "CHE123456788")
    small = seller_ids(
        factories.company(vat_number=VatNumber.parse("CHE-123.456.788"), small_business=True)
    )
    assert (small.vat_id, small.legal_id) == (None, "CHE123456788")
    # Typed without space before MWST: the UID is still its first twelve characters.
    glued = seller_ids(factories.company(vat_number=VatNumber("CHE-123.456.788MWST")))
    assert (glued.vat_id, glued.legal_id) == ("CHE123456788MWST", "CHE123456788")
    nothing = seller_ids(factories.company(vat_number=None))
    assert (nothing.vat_id, nothing.tax_number, nothing.legal_id, nothing.legal_info) == (
        None,
        None,
        None,
        None,
    )


def test_a_buyer_with_a_contact_and_a_post_office_box() -> None:
    printed = model(samples()["de-authority"])
    assert printed.recipient is not None
    address = replace(
        printed.recipient.address, street="", house_number="", supplement="Postfach 12"
    )
    recipient = replace(printed.recipient, email=None, address=address)
    root = fromstring(WRITER.xml(replace(printed, recipient=recipient), EInvoiceProfile.EN16931))  # noqa: S314
    contact = f"{BUYER}/ram:DefinedTradeContact"
    assert text(root, f"{contact}/ram:PersonName") == "Frau Beispiel"
    assert absent(root, f"{contact}/ram:EmailURIUniversalCommunication")
    assert absent(root, f"{contact}/ram:TelephoneUniversalCommunication")
    assert texts(root, f"{BUYER}/ram:PostalTradeAddress/ram:LineOne") == ["Postfach 12"]
    assert absent(root, f"{BUYER}/ram:PostalTradeAddress/ram:LineTwo")
    seller = f"{SELLER}/ram:PostalTradeAddress"
    assert texts(root, f"{seller}/ram:LineOne") == ["Hauptstraße 7"]


QUANTITIES = st.decimals(min_value=Decimal(-20), max_value=Decimal(50), places=2).filter(bool)
PRICES = st.decimals(min_value=Decimal("0.05"), max_value=Decimal(5000), places=2)
DISCOUNTS = st.sampled_from([Decimal(0), Decimal(5), Decimal("12.5"), Decimal(50)])
RATES = st.sampled_from([STANDARD, REDUCED, SPECIAL, None])
"""A rate's preset, or None for a pass-through item."""


@st.composite
def drafts(draw: st.DrawFn) -> DraftInput:
    lines = tuple(
        LineInput(
            kind=LineKind.ITEM,
            description=f"Position {index}",
            quantity=str(draw(QUANTITIES)),
            unit_price=str(draw(PRICES)),
            discount_percent=str(draw(DISCOUNTS)),
            tax_rate_id=None if preset is None else factories.rate_id(preset),
            pass_through=preset is None,
        )
        for index, preset in enumerate(draw(st.lists(RATES, min_size=1, max_size=6)))
    )
    sample = samples()["ch-domestic"].draft
    taxed = any(not line.pass_through for line in lines)
    return replace(
        sample,
        lines=lines,
        price_mode=draw(st.sampled_from(PriceMode)),
        # Pass-through items alone take no document discount.
        discount_value=str(draw(DISCOUNTS)) if taxed else "0",
        reference="",
        service_from=None,
        service_to=None,
    )


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(drafts(), st.booleans())
def test_every_line_adds_up(draft: DraftInput, cancel: bool) -> None:
    """Quantity x net price less allowance plus charge is the line amount, to the cent."""
    sample = replace(samples()["ch-domestic"], draft=draft, cancel=cancel)
    try:
        printed = model(sample)
    except ValidationError:
        # Invoices with a total of zero or below are refused when issuing.
        return
    root = fromstring(WRITER.xml(printed, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    for item in root.findall(LINES, NAMESPACES):
        quantity = amount(item, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity")
        price = amount(
            item, "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount"
        )
        assert price >= 0
        adjustments = Decimal(0)
        for adjustment in item.findall(
            "ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeAllowanceCharge", NAMESPACES
        ):
            value = amount(adjustment, "ram:ActualAmount")
            charge = text(adjustment, "ram:ChargeIndicator/udt:Indicator") == "true"
            adjustments += value if charge else -value
            assert not absent(adjustment, "ram:ReasonCode") or not absent(adjustment, "ram:Reason")
        net = amount(
            item,
            "ram:SpecifiedLineTradeSettlement/"
            "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount",
        )
        assert round_half_up(quantity * price, Decimal("0.01")) + adjustments == net
    check_sums(root)
    assert amount(root, f"{SUMMATION}/ram:DuePayableAmount") == abs(
        printed.view.totals.total.amount
    )


def test_a_credit_note_as_xrechnung_names_the_account_of_the_invoice() -> None:
    root = xml("de-authority-cancellation", EInvoiceProfile.XRECHNUNG)
    assert text(root, "rsm:ExchangedDocument/ram:TypeCode") == "381"
    means = f"{SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans"
    assert text(root, f"{means}/ram:TypeCode") == "58"
    assert text(root, f"{means}/ram:PayeePartyCreditorFinancialAccount/ram:IBANID") == (
        "DE89370400440532013000"
    )
    # Embedded in the PDF, a credit note asks for no payment.
    assert absent(xml("de-authority-cancellation"), means)


def test_euros_go_to_the_iban_as_sepa_payments_also_with_a_qr_iban() -> None:
    printed = model(samples()["ch-domestic"])
    assert printed.bank_account is not None
    assert printed.bank_account.qr_iban is not None
    means = f"{SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans"
    francs = fromstring(WRITER.xml(printed, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    assert text(francs, f"{means}/ram:PayeePartyCreditorFinancialAccount/ram:IBANID") == (
        factories.CH_QR_IBAN
    )
    assert text(francs, f"{means}/ram:TypeCode") == "30"
    euro = replace(
        printed,
        bank_account=replace(printed.bank_account, currency=Currency.EUR),
        view=replace(
            printed.view,
            totals=replace(
                printed.view.totals,
                currency=Currency.EUR,
                total=Money(printed.view.totals.total.amount, Currency.EUR),
            ),
        ),
    )
    root = fromstring(WRITER.xml(euro, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    assert text(root, f"{means}/ram:PayeePartyCreditorFinancialAccount/ram:IBANID") == (
        printed.bank_account.iban.value
    )
    assert text(root, f"{means}/ram:TypeCode") == "58"
    assert text(root, f"{SETTLEMENT}/ram:PaymentReference").startswith("RF")


def test_discounted_credit_lines_keep_their_discount() -> None:
    root = xml("de-mixed")
    credit = root.findall(LINES, NAMESPACES)[-1]
    assert text(credit, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity") == "-2"
    discount = "ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeAllowanceCharge"
    # -2 x 33.33 = -66.66, less 15 %: -56.66; the discount is negative like the line.
    assert text(credit, f"{discount}/ram:ActualAmount") == "-10.00"
    assert text(credit, f"{discount}/ram:ReasonCode") == "95"
    taxes = f"{SETTLEMENT}/ram:ApplicableTradeTax"
    assert texts(root, f"{taxes}/ram:CategoryCode") == ["S", "Z", "E"]
    assert text(root, "rsm:ExchangedDocument/ram:IncludedNote/ram:Content") == (
        'Projekt "A & B" <2026>'
    )


def test_gross_rounding_is_a_line_charge_or_allowance() -> None:
    root = xml("ch-domestic-gross")
    reasons = texts(
        root,
        f"{LINES}/ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeAllowanceCharge/ram:Reason",
    )
    assert set(reasons) <= {"Rundung"}
    assert reasons


def test_gross_rounding_can_be_a_line_charge() -> None:
    def reduced(quantity: str, price: str) -> LineInput:
        return LineInput(
            kind=LineKind.ITEM,
            description="Buch",
            quantity=quantity,
            unit_price=price,
            tax_rate_id=factories.rate_id(REDUCED),
        )

    sample = samples()["ch-domestic"]
    draft = replace(
        sample.draft,
        lines=(reduced("6", "82.06"), reduced("9", "31.11"), reduced("5", "96.27")),
        price_mode=PriceMode.GROSS,
        discount_value=None,
    )
    root = fromstring(WRITER.xml(model(replace(sample, draft=draft)), EInvoiceProfile.EN16931))  # noqa: S314 - our own output
    charges = root.findall(
        f"{LINES}/ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeAllowanceCharge", NAMESPACES
    )
    assert [
        (text(item, "ram:ChargeIndicator/udt:Indicator"), text(item, "ram:ActualAmount"))
        for item in charges
    ] == [("true", "0.01")]
    assert texts(
        root,
        f"{LINES}/ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeAllowanceCharge/ram:Reason",
    ) == ["Rundung"]
    check_sums(root)


@pytest.mark.parametrize("profile", list(EInvoiceProfile))
def test_a_third_party_that_collects_is_the_payee(profile: EInvoiceProfile) -> None:
    root = xml("de-third-party", profile)
    assert text(root, f"{SETTLEMENT}/ram:PayeeTradeParty/ram:Name") == "Factoring Beispiel GmbH"
    account = f"{SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans"
    assert text(root, f"{account}/ram:PayeePartyCreditorFinancialAccount/ram:IBANID") == (
        "AT611904300234573201"
    )
    # The seller stays the company.
    assert text(root, f"{SELLER}/ram:Name") == "Beispiel Software GmbH"
    settlement = root.find(SETTLEMENT, NAMESPACES)
    assert settlement is not None
    names = [child.tag.rsplit("}", 1)[1] for child in settlement]
    assert names.index("InvoiceCurrencyCode") < names.index("PayeeTradeParty")
    assert names.index("PayeeTradeParty") < names.index("SpecifiedTradeSettlementPaymentMeans")


def test_own_accounts_name_no_payee() -> None:
    assert absent(xml("de-domestic-gross"), f"{SETTLEMENT}/ram:PayeeTradeParty")
    swiss = xml("ch-third-party")
    assert text(swiss, f"{SETTLEMENT}/ram:PayeeTradeParty/ram:Name") == "Inkasso Beispiel AG"


# --- Pass-through items (ADR 0039) -------------------------------------------------

TAXES = f"{SETTLEMENT}/ram:ApplicableTradeTax"
LINE_TAX = f"{LINES}/ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax"
LINE_NETS = (
    f"{LINES}/ram:SpecifiedLineTradeSettlement/"
    "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount"
)
PASS_THROUGH_TEXT = "Durchlaufende Posten (im Namen und auf Rechnung des Kunden bezahlt)"


@pytest.mark.parametrize("profile", list(EInvoiceProfile))
def test_pass_through_lines_are_exempt_for_repayment_of_expenditures(
    profile: EInvoiceProfile,
) -> None:
    root = xml("de-pass-through", profile)
    check_sums(root)
    assert texts(root, f"{TAXES}/ram:CategoryCode") == ["S", "E"]
    assert amounts(root, f"{TAXES}/ram:RateApplicablePercent") == [Decimal(19), Decimal(0)]
    # 1875 less 5 % = 1781.25; the pass-through lines keep all of 250.37 + 40.
    assert amounts(root, f"{TAXES}/ram:BasisAmount") == [Decimal("1781.25"), Decimal("290.37")]
    assert amounts(root, f"{TAXES}/ram:CalculatedAmount") == [Decimal("338.44"), Decimal(0)]
    assert texts(root, f"{TAXES}/ram:ExemptionReason") == [PASS_THROUGH_TEXT]
    assert texts(root, f"{TAXES}/ram:ExemptionReasonCode") == ["VATEX-EU-79-C"]
    # One allowance: the document discount of the taxed lines only.
    assert texts(
        root,
        f"{SETTLEMENT}/ram:SpecifiedTradeAllowanceCharge/ram:CategoryTradeTax/ram:CategoryCode",
    ) == ["S"]
    assert texts(root, f"{LINE_TAX}/ram:CategoryCode") == ["S", "E", "E"]
    assert amounts(root, LINE_NETS) == [Decimal("1875.00"), Decimal("250.37"), Decimal("40.00")]
    assert texts(root, f"{LINES}/ram:AssociatedDocumentLineDocument/ram:LineID") == ["1", "2", "3"]
    assert amount(root, f"{SUMMATION}/ram:TaxBasisTotalAmount") == Decimal("2071.62")
    assert amount(root, f"{SUMMATION}/ram:DuePayableAmount") == Decimal("2410.06")


def test_exempt_lines_and_pass_through_lines_share_their_breakdown() -> None:
    root = xml("de-pass-through-exempt")
    check_sums(root)
    assert texts(root, f"{TAXES}/ram:CategoryCode") == ["S", "E"]
    assert amounts(root, f"{TAXES}/ram:BasisAmount") == [Decimal("1875.00"), Decimal("450.37")]
    [reason] = texts(root, f"{TAXES}/ram:ExemptionReason")
    assert reason == f"Steuerbefreite Leistung {PASS_THROUGH_TEXT}"
    assert absent(root, f"{TAXES}/ram:ExemptionReasonCode")


def test_swiss_pass_through_lines_come_after_the_positions() -> None:
    root = xml("ch-pass-through")
    check_sums(root)
    assert texts(root, f"{TAXES}/ram:CategoryCode") == ["S", "S", "E"]
    assert texts(root, f"{LINES}/ram:SpecifiedTradeProduct/ram:Name") == [
        "Beratung",
        "Fachbuch",
        "Gebühr Handelsregister",
    ]
    assert texts(root, f"{TAXES}/ram:ExemptionReasonCode") == ["VATEX-EU-79-C"]
    assert amount(root, f"{SUMMATION}/ram:DuePayableAmount") * 20 % 1 == 0


def test_a_cancelled_pass_through_line_is_credited() -> None:
    root = xml("ch-pass-through-cancellation")
    check_sums(root)
    assert texts(root, f"{TAXES}/ram:CategoryCode") == ["S", "E"]
    assert amounts(root, f"{TAXES}/ram:BasisAmount") == [Decimal("1875.00"), Decimal("250.37")]


def test_outside_vat_the_pass_through_lines_join_the_only_breakdown() -> None:
    root = xml("ch-small-business-pass-through")
    check_sums(root)
    assert texts(root, f"{TAXES}/ram:CategoryCode") == ["O"]
    assert amounts(root, f"{TAXES}/ram:BasisAmount") == [Decimal("2125.37")]
    assert texts(root, f"{TAXES}/ram:ExemptionReasonCode") == ["VATEX-EU-O"]
    assert texts(root, f"{LINE_TAX}/ram:CategoryCode") == ["O", "O"]
    assert absent(root, f"{LINE_TAX}/ram:RateApplicablePercent")


def test_pass_through_lines_alone() -> None:
    sample = samples()["de-pass-through"]
    # Without the document discount, which pass-through items alone do not take.
    only = replace(
        sample, draft=replace(sample.draft, lines=(sample.draft.lines[1],), discount_value="0")
    )
    printed = model(only)
    assert problems(printed, EInvoiceProfile.EN16931) == ()
    root = fromstring(WRITER.xml(printed, EInvoiceProfile.EN16931))  # noqa: S314 - our own
    check_sums(root)
    assert texts(root, f"{TAXES}/ram:CategoryCode") == ["E"]
    assert texts(root, f"{TAXES}/ram:ExemptionReasonCode") == ["VATEX-EU-79-C"]
    small = samples()["ch-small-business-pass-through"]
    alone = replace(small, draft=replace(small.draft, lines=(small.draft.lines[1],)))
    outside = fromstring(  # noqa: S314 - our own output
        WRITER.xml(model(alone), EInvoiceProfile.EN16931)
    )
    check_sums(outside)
    assert texts(outside, f"{TAXES}/ram:CategoryCode") == ["O"]
    assert texts(outside, f"{TAXES}/ram:ExemptionReasonCode") == ["VATEX-EU-O"]


def test_pass_through_lines_need_the_sellers_tax_id() -> None:
    sample = samples()["de-pass-through"]
    draft = replace(sample.draft, lines=(sample.draft.lines[1],), discount_value="0")
    printed = model(replace(sample, draft=draft))
    company = replace(printed.company, vat_number=None, tax_number="")
    assert problems(replace(printed, company=company), EInvoiceProfile.EN16931) == (
        EInvoiceProblem.SELLER_TAX_ID_MISSING,
    )
