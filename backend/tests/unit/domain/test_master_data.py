from decimal import Decimal

import pytest

from rhinvoice.domain.company.bank_account import BankAccount, paying_account
from rhinvoice.domain.company.print_layout import FooterAccounts, accounts_in_footer
from rhinvoice.domain.customer.customer import CustomerKind
from rhinvoice.domain.shared.country import Country, CountryCode
from rhinvoice.domain.shared.errors import ValidationError
from rhinvoice.domain.shared.iban import Iban
from rhinvoice.domain.shared.identifier import new_id
from rhinvoice.domain.shared.money import Currency
from rhinvoice.domain.tax.category import TaxCategory
from tests.unit.domain import factories
from tests.unit.domain.factories import CH_IBAN, CH_QR_IBAN

# --- Company ---------------------------------------------------------------


def test_company_defaults_and_normalisation() -> None:
    company = factories.company(name="  Muster GmbH ", phone=" +41 44 000 00 00 ")
    assert company.name == "Muster GmbH"
    assert company.phone == "+41 44 000 00 00"
    assert company.country is Country.CH
    assert company.cash_rounding is True
    assert company.small_business is False
    assert company.payment_terms_days == 30
    assert company.accent_hue == 250
    assert company.fiscal_year_start_month == 1


@pytest.mark.parametrize(
    ("overrides", "field", "message"),
    [
        ({"name": " "}, "name", "name is required"),
        ({"website": "x" * 101}, "website", "website must be at most 100 characters long"),
        ({"tax_number": "x" * 101}, "tax_number", "tax_number must be at most 100 characters long"),
        (
            {"commercial_register": "x" * 201},
            "commercial_register",
            "commercial_register must be at most 200 characters long",
        ),
        (
            {"address": factories.address(country=CountryCode("FR"))},
            "country",
            "the company must be located in CH, LI, DE or AT",
        ),
        (
            {"payment_terms_days": -1},
            "payment_terms_days",
            "payment terms must be between 0 and 365 days",
        ),
        (
            {"payment_terms_days": 366},
            "payment_terms_days",
            "payment terms must be between 0 and 365 days",
        ),
        ({"accent_hue": -1}, "accent_hue", "accent hue must be between 0 and 359"),
        ({"accent_hue": 360}, "accent_hue", "accent hue must be between 0 and 359"),
        (
            {"fiscal_year_start_month": 0},
            "fiscal_year_start_month",
            "the fiscal year must start in a month from 1 to 12",
        ),
        (
            {"fiscal_year_start_month": 13},
            "fiscal_year_start_month",
            "the fiscal year must start in a month from 1 to 12",
        ),
    ],
)
def test_company_validation(overrides: dict[str, object], field: str, message: str) -> None:
    with pytest.raises(ValidationError) as error:
        factories.company(**overrides)
    assert error.value.details == {field: message}


def test_company_boundaries_are_valid() -> None:
    assert factories.company(payment_terms_days=0, accent_hue=0).accent_hue == 0
    assert factories.company(payment_terms_days=365, accent_hue=359).payment_terms_days == 365
    assert factories.company(fiscal_year_start_month=12).fiscal_year_start_month == 12
    for country in ("LI", "DE", "AT"):
        assert factories.company(
            address=factories.address(country=CountryCode(country))
        ).country == Country(country)


# --- Bank account -------------------------------------------------------------


def test_bank_account_without_qr_iban() -> None:
    account = factories.bank_account()
    assert account.qr_iban is None
    assert account.bic is None


def test_bank_account_with_qr_iban() -> None:
    account = factories.bank_account(
        qr_iban=Iban(CH_QR_IBAN), bank_name=" Bank ", holder=" Muster "
    )
    assert account.bank_name == "Bank"
    assert account.holder == "Muster"
    assert not account.is_default
    assert account.as_default(is_default=True).is_default
    assert not account.as_default(is_default=True).as_default(is_default=False).is_default


@pytest.mark.parametrize(
    ("overrides", "field", "message"),
    [
        ({"bank_name": ""}, "bank_name", "bank_name is required"),
        ({"holder": "x" * 71}, "holder", "holder must be at most 70 characters long"),
        ({"holder": " "}, "holder", "holder is required"),
        (
            {"iban": Iban(CH_QR_IBAN)},
            "iban",
            "this is a QR-IBAN; enter it as QR-IBAN and the regular IBAN here",
        ),
        (
            {"qr_iban": Iban(CH_IBAN)},
            "qr_iban",
            "a QR-IBAN is a CH/LI IBAN with an institution id from 30000 to 31999",
        ),
        (
            {"iban": Iban("LI21088100002324013AA"), "qr_iban": Iban(CH_QR_IBAN)},
            "qr_iban",
            "QR-IBAN and IBAN must be from the same country",
        ),
    ],
)
def test_bank_account_validation(overrides: dict[str, object], field: str, message: str) -> None:
    with pytest.raises(ValidationError) as error:
        factories.bank_account(**overrides)
    assert error.value.details == {field: message}


# --- Third-party accounts and the account a document is paid to ----------------------


def test_own_account_has_no_holder_address() -> None:
    account = factories.bank_account(holder_address=factories.address(city="Vaduz"))
    assert account.third_party is False
    # Ignored for own accounts: the company's address applies.
    assert account.holder_address is None
    company_address = factories.address(city="Chur")
    assert account.creditor_address(company_address) == company_address


def test_third_party_account_keeps_its_address() -> None:
    address = factories.address(street="Zahlweg", city="Basel", postal_code="4001")
    account = factories.bank_account(third_party=True, holder_address=address)
    assert account.third_party is True
    assert account.holder_address == address
    assert account.creditor_address(factories.address(city="Chur")) == address


def test_third_party_account_needs_the_holder_address() -> None:
    with pytest.raises(ValidationError) as error:
        factories.bank_account(third_party=True)
    assert error.value.details == {
        "holder_address": "a third party's account needs the holder's address"
    }
    assert error.value.code == "holder_address_missing"


def _accounts() -> tuple[BankAccount, ...]:
    return (
        factories.bank_account(is_default=False),
        factories.bank_account(is_default=True),
        factories.bank_account(currency=Currency.EUR, is_default=True),
        factories.bank_account(currency=Currency.EUR),
    )


def test_paying_account_is_the_default_without_a_choice() -> None:
    accounts = _accounts()
    assert paying_account(accounts, Currency.CHF, None) is accounts[1]
    assert paying_account(accounts, Currency.EUR, None) is accounts[2]
    assert paying_account(accounts[:2], Currency.EUR, None) is None
    assert paying_account((), Currency.CHF, None) is None


def test_paying_account_is_the_chosen_one() -> None:
    accounts = _accounts()
    assert paying_account(accounts, Currency.CHF, accounts[0].id) is accounts[0]
    assert paying_account(accounts, Currency.EUR, accounts[3].id) is accounts[3]


def test_paying_account_falls_back_when_the_choice_is_gone_or_in_another_currency() -> None:
    accounts = _accounts()
    assert paying_account(accounts, Currency.CHF, new_id()) is accounts[1]
    assert paying_account(accounts, Currency.CHF, accounts[3].id) is accounts[1]


# --- Customer -----------------------------------------------------------------


def test_company_customer() -> None:
    customer = factories.customer(
        company_name=" Beispiel AG ",
        department=" Finanzen ",
        contact_person=" Frau Muster ",
        buyer_reference=" 04011000-1234512345-06 ",
    )
    assert customer.display_name == "Beispiel AG"
    assert customer.is_business
    assert customer.department == "Finanzen"
    assert customer.contact_person == "Frau Muster"
    assert customer.buyer_reference == "04011000-1234512345-06"
    assert factories.customer().buyer_reference == ""
    archived = customer.archive()
    assert archived.archived is True
    assert archived.restore().archived is False


def test_person_customer() -> None:
    customer = factories.customer(
        kind=CustomerKind.PERSON,
        company_name="",
        salutation="Herr",
        first_name=" Max ",
        last_name=" Muster ",
        department="Finanzen",
    )
    # A person has no department, whatever an import or a client sends.
    assert customer.department == ""
    assert customer.display_name == "Max Muster"
    assert customer.person_name == "Max Muster"
    assert not customer.is_business
    assert (
        factories.customer(
            kind=CustomerKind.PERSON, company_name="", last_name="Muster"
        ).display_name
        == "Muster"
    )


@pytest.mark.parametrize(
    ("overrides", "field", "message"),
    [
        ({"number": " "}, "number", "number is required"),
        ({"number": "1" * 21}, "number", "number must be at most 20 characters long"),
        ({"company_name": ""}, "company_name", "company_name is required"),
        (
            {"kind": CustomerKind.PERSON, "company_name": "", "last_name": ""},
            "last_name",
            "last_name is required",
        ),
        ({"salutation": "x" * 51}, "salutation", "salutation must be at most 50 characters long"),
        ({"first_name": "x" * 51}, "first_name", "first_name must be at most 50 characters long"),
        (
            {"department": "x" * 71},
            "department",
            "department must be at most 70 characters long",
        ),
        (
            {"contact_person": "x" * 71},
            "contact_person",
            "contact_person must be at most 70 characters long",
        ),
        ({"phone": "1" * 51}, "phone", "phone must be at most 50 characters long"),
        (
            {"buyer_reference": "x" * 101},
            "buyer_reference",
            "buyer_reference must be at most 100 characters long",
        ),
        ({"group": "x" * 51}, "group", "group must be at most 50 characters long"),
        ({"note": "x" * 4001}, "note", "note must be at most 4000 characters long"),
        (
            {"default_discount": Decimal("-0.01")},
            "default_discount",
            "discount must be between 0 and 100 percent",
        ),
        (
            {"default_discount": Decimal("100.01")},
            "default_discount",
            "discount must be between 0 and 100 percent",
        ),
        (
            {"payment_terms_days": -1},
            "payment_terms_days",
            "payment terms must be between 0 and 365 days",
        ),
        (
            {"payment_terms_days": 366},
            "payment_terms_days",
            "payment terms must be between 0 and 365 days",
        ),
    ],
)
def test_customer_validation(overrides: dict[str, object], field: str, message: str) -> None:
    with pytest.raises(ValidationError) as error:
        factories.customer(**overrides)
    assert error.value.details == {field: message}


def test_customer_boundaries() -> None:
    assert (
        factories.customer(default_discount=Decimal(100), payment_terms_days=365).default_discount
        == 100
    )
    assert (
        factories.customer(default_discount=Decimal(0), payment_terms_days=0).payment_terms_days
        == 0
    )
    assert factories.customer(note=" a \r\n b ").note == "a\n b"


# --- Article -----------------------------------------------------------


def test_article() -> None:
    article = factories.article(
        name=" Beratung ",
        description=" Zeile 1 \nZeile 2 ",
        prices={Currency.CHF: Decimal("150.1234"), Currency.EUR: Decimal(0)},
    )
    assert article.name == "Beratung"
    assert article.description == "Zeile 1\nZeile 2"
    assert article.price(Currency.EUR) == Decimal(0)
    assert article.price(Currency.CHF) == Decimal("150.1234")
    assert factories.article(prices={}).price(Currency.CHF) is None
    assert article.archive().archived is True
    assert article.archive().restore().archived is False
    assert factories.article(prices={Currency.CHF: Decimal("99999999.9999")}).price(Currency.CHF)
    passed = factories.article(tax_category=TaxCategory.PASS_THROUGH, tax_rate_id=None)
    assert passed.tax_rate_id is None
    # Saved before the company had its rates: the default rate (migration 0027).
    assert factories.article(tax_rate_id=None).tax_category is TaxCategory.STANDARD


@pytest.mark.parametrize(
    ("overrides", "field", "message"),
    [
        ({"number": ""}, "number", "number is required"),
        ({"name": ""}, "name", "name is required"),
        ({"name": "x" * 121}, "name", "name must be at most 120 characters long"),
        ({"group": "x" * 51}, "group", "group must be at most 50 characters long"),
        (
            {"description": "x" * 4001},
            "description",
            "description must be at most 4000 characters long",
        ),
        (
            {"prices": {Currency.CHF: Decimal("-0.01")}},
            "prices.CHF",
            "price must be between 0 and 99999999.9999",
        ),
        (
            {"prices": {Currency.EUR: Decimal(100000000)}},
            "prices.EUR",
            "price must be between 0 and 99999999.9999",
        ),
        (
            {"prices": {Currency.CHF: Decimal("1.00001")}},
            "prices.CHF",
            "price must have at most 4 decimal places",
        ),
        (
            {"tax_category": TaxCategory.PASS_THROUGH},
            "tax_rate_id",
            "a pass-through item has no tax rate",
        ),
    ],
)
def test_article_validation(overrides: dict[str, object], field: str, message: str) -> None:
    with pytest.raises(ValidationError) as error:
        factories.article(**overrides)
    assert error.value.details == {field: message}


# --- Accounts in the footer -----------------------------------------------------------


def _footer_accounts() -> tuple[BankAccount, BankAccount, BankAccount]:
    own_chf = factories.bank_account(is_default=True)
    own_eur = factories.bank_account(currency=Currency.EUR, is_default=True)
    provider = factories.bank_account(
        third_party=True, holder="Inkasso AG", holder_address=factories.address()
    )
    return own_chf, own_eur, provider


def test_footer_lists_no_account() -> None:
    own_chf, own_eur, provider = _footer_accounts()
    accounts = (own_chf, own_eur, provider)
    assert accounts_in_footer(FooterAccounts.NONE, own_chf, accounts) == ()
    assert accounts_in_footer(FooterAccounts.NONE, provider, accounts) == ()


def test_footer_lists_the_paying_account() -> None:
    own_chf, own_eur, provider = _footer_accounts()
    accounts = (own_chf, own_eur, provider)
    assert accounts_in_footer(FooterAccounts.INVOICE_CURRENCY, own_chf, accounts) == (own_chf,)
    assert accounts_in_footer(FooterAccounts.INVOICE_CURRENCY, provider, accounts) == (provider,)
    assert accounts_in_footer(FooterAccounts.INVOICE_CURRENCY, None, accounts) == ()


def test_footer_lists_own_accounts_and_a_paying_third_party() -> None:
    own_chf, own_eur, provider = _footer_accounts()
    accounts = (own_chf, provider, own_eur)
    assert accounts_in_footer(FooterAccounts.ALL, own_chf, accounts) == (own_chf, own_eur)
    assert accounts_in_footer(FooterAccounts.ALL, None, accounts) == (own_chf, own_eur)
    assert accounts_in_footer(FooterAccounts.ALL, provider, accounts) == (
        own_chf,
        own_eur,
        provider,
    )


def test_footer_without_known_accounts_lists_the_paying_one() -> None:
    own_chf, _, provider = _footer_accounts()
    assert accounts_in_footer(FooterAccounts.ALL, own_chf, ()) == (own_chf,)
    assert accounts_in_footer(FooterAccounts.ALL, provider, ()) == (provider,)
    assert accounts_in_footer(FooterAccounts.ALL, None, ()) == ()
