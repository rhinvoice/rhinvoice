import pytest
from fastapi.testclient import TestClient

from rhinvoice.domain.shared.identifier import new_id
from rhinvoice.domain.tax.presets import REDUCED, STANDARD
from tests.unit.domain import factories
from tests.unit.domain.factories import CH_IBAN, CH_QR_IBAN

ADDRESS = {
    "street": "Bahnhofstrasse",
    "house_number": "1",
    "postal_code": "8001",
    "city": "Zürich",
    "country": "CH",
}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def test_endpoints_require_login(client: TestClient) -> None:
    for path in (
        "/api/company",
        "/api/customers",
        "/api/articles",
        "/api/bank-accounts",
        "/api/number-sequences",
        "/api/number-sequences/fiscal-year",
        "/api/number-sequences/invoice/next",
    ):
        assert client.get(path).status_code == 401, path
    refused = client.put("/api/number-sequences/fiscal-year", json={"start_month": 10})
    assert refused.status_code == 401


def test_company_lifecycle(user_client: TestClient) -> None:
    missing = user_client.get("/api/company")
    assert missing.status_code == 404
    assert missing.json()["error"]["message"] == "the company has not been set up yet"
    body = {
        "name": "Muster GmbH",
        "address": ADDRESS,
        "default_currency": "CHF",
        "email": "info@muster.example",
        "vat_number": "CHE-123.456.788 MWST",
    }
    saved = user_client.put("/api/company", json=body)
    assert saved.status_code == 200, saved.text
    company = saved.json()
    assert company["country"] == "CH"
    assert company["vat_number"] == "CHE-123.456.788 MWST"
    # The 5-centime rounding is a choice, off unless switched on.
    assert company["cash_rounding"] is False
    assert user_client.get("/api/company").json() == company


def test_unknown_country_codes_are_rejected(user_client: TestClient) -> None:
    body = {"kind": "company", "company_name": "X", "address": {**ADDRESS, "country": "XX"}}
    response = user_client.post("/api/customers", json=body)
    assert response.status_code == 422
    assert "address.country" in response.json()["error"]["details"]


def test_company_must_be_in_a_supported_country(user_client: TestClient) -> None:
    body = {"name": "X", "address": {**ADDRESS, "country": "FR"}, "default_currency": "EUR"}
    response = user_client.put("/api/company", json=body)
    assert response.status_code == 422
    assert "address.country" in response.json()["error"]["details"]


def test_invalid_vat_number_is_a_domain_validation_error(user_client: TestClient) -> None:
    body = {
        "name": "X",
        "address": ADDRESS,
        "default_currency": "CHF",
        "vat_number": "CHE-123.456.789",
    }
    response = user_client.put("/api/company", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {
        "vat_number": "the check digit of the Swiss UID is wrong"
    }


def test_logo_upload(user_client: TestClient) -> None:
    assert user_client.get("/api/company/logo").status_code == 404
    uploaded = user_client.put("/api/company/logo", files={"file": ("logo.png", PNG, "image/png")})
    assert uploaded.status_code == 200
    assert uploaded.json() == {"media_type": "image/png", "size": len(PNG)}
    logo = user_client.get("/api/company/logo")
    assert logo.content == PNG
    assert logo.headers["content-type"] == "image/png"
    rejected = user_client.put(
        "/api/company/logo", files={"file": ("x.svg", b"<svg/>", "image/svg+xml")}
    )
    assert rejected.status_code == 422
    assert user_client.delete("/api/company/logo").status_code == 204
    assert user_client.get("/api/company/logo").status_code == 404


def test_logo_size_limit(user_client: TestClient) -> None:
    huge = PNG + b"\x00" * (1024 * 1024)
    response = user_client.put("/api/company/logo", files={"file": ("big.png", huge, "image/png")})
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {"logo": "the logo must be at most 1 MB"}


def test_bank_accounts(user_client: TestClient) -> None:
    created = user_client.post(
        "/api/bank-accounts",
        json={
            "currency": "CHF",
            "bank_name": "Musterbank",
            "holder": "Muster",
            "iban": CH_IBAN,
            "qr_iban": CH_QR_IBAN,
        },
    )
    assert created.status_code == 201, created.text
    account = created.json()
    assert account["is_default"] is True
    assert account["iban_formatted"] == "CH93 0076 2011 6238 5295 7"
    updated = user_client.put(
        f"/api/bank-accounts/{account['id']}",
        json={
            "currency": "CHF",
            "bank_name": "Neue Bank",
            "holder": "Muster",
            "iban": CH_IBAN,
            "bic": "UBSWCHZH80A",
        },
    )
    assert updated.json()["bank_name"] == "Neue Bank"
    assert updated.json()["qr_iban"] is None
    assert [a["id"] for a in user_client.get("/api/bank-accounts").json()] == [account["id"]]
    bad = user_client.post(
        "/api/bank-accounts",
        json={"currency": "CHF", "bank_name": "X", "holder": "X", "iban": "CH9300762011623852958"},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["details"] == {
        "iban": "IBAN check digits are wrong, please check for typos"
    }
    assert user_client.delete(f"/api/bank-accounts/{account['id']}").status_code == 204
    assert user_client.delete(f"/api/bank-accounts/{account['id']}").status_code == 404


def test_customers(user_client: TestClient) -> None:
    body = {
        "kind": "company",
        "company_name": "Müller AG",
        "department": "Finanzen",
        "contact_person": "Frau Muster",
        "address": ADDRESS,
        "delivery_address": {**ADDRESS, "country": "LI", "city": "Vaduz", "postal_code": "9490"},
        "default_discount": "2.5",
        "default_currency": "EUR",
    }
    created = user_client.post("/api/customers", json=body)
    assert created.status_code == 201, created.text
    customer = created.json()
    assert customer["number"] == "1001"
    assert customer["display_name"] == "Müller AG"
    assert customer["department"] == "Finanzen"
    assert customer["default_discount"] == "2.5"
    assert customer["delivery_address"]["city"] == "Vaduz"
    assert user_client.get(f"/api/customers/{customer['id']}").json() == customer

    person = user_client.post(
        "/api/customers",
        json={
            "kind": "person",
            "first_name": "Max",
            "last_name": "Muster",
            "address": ADDRESS,
            "email": "max@example.com",
        },
    ).json()
    assert person["display_name"] == "Max Muster"

    page = user_client.get("/api/customers", params={"q": "muller"}).json()
    assert page["total"] == 1
    assert page["items"][0]["id"] == customer["id"]
    by_name = user_client.get("/api/customers", params={"sort": "name", "direction": "desc"}).json()
    assert [c["id"] for c in by_name["items"]] == [person["id"], customer["id"]]

    archived = user_client.post(f"/api/customers/{customer['id']}/archive").json()
    assert archived["archived"] is True
    assert user_client.get("/api/customers").json()["total"] == 1
    assert user_client.get("/api/customers", params={"include_archived": True}).json()["total"] == 2
    assert user_client.post(f"/api/customers/{customer['id']}/restore").json()["archived"] is False

    renamed = user_client.put(
        f"/api/customers/{customer['id']}", json={**body, "company_name": "Müller & Co."}
    )
    assert renamed.json()["company_name"] == "Müller & Co."
    assert renamed.json()["number"] == "1001"

    duplicate = user_client.post("/api/customers", json={**body, "number": "1001"})
    assert duplicate.status_code == 409
    assert user_client.get("/api/customers/00000000-0000-0000-0000-000000000000").status_code == 404


def test_customer_validation(user_client: TestClient) -> None:
    response = user_client.post("/api/customers", json={"kind": "company", "address": ADDRESS})
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {"company_name": "company_name is required"}
    bad_discount = user_client.post(
        "/api/customers",
        json={
            "kind": "company",
            "company_name": "X",
            "address": ADDRESS,
            "default_discount": "101",
        },
    )
    assert bad_discount.status_code == 422
    unknown_param = user_client.get("/api/customers", params={"limit": 0})
    assert unknown_param.status_code == 422


@pytest.mark.usefixtures("customer_id")
def test_articles(user_client: TestClient) -> None:
    created = user_client.post(
        "/api/articles",
        json={
            "name": "Beratung",
            "unit_id": str(factories.unit_id("HUR")),
            "prices": {"CHF": "150.00", "EUR": "160"},
            "group": "Dienstleistung",
        },
    )
    assert created.status_code == 201, created.text
    article = created.json()
    assert article["number"] == "1"
    assert article["unit_id"] == str(factories.unit_id("HUR"))
    assert article["prices"] == {"CHF": "150.00", "EUR": "160.00"}
    assert user_client.get(f"/api/articles/{article['id']}").json() == article
    assert (article["tax_category"], article["tax_rate_id"]) == (
        "standard",
        str(factories.rate_id(STANDARD)),
    )
    book = {"name": "Buch", "tax_rate_id": str(factories.rate_id(REDUCED))}
    assert user_client.post("/api/articles", json=book).json()["tax_rate_id"] == book["tax_rate_id"]
    fee = user_client.post("/api/articles", json={"name": "Gebühr", "pass_through": True}).json()
    assert (fee["tax_category"], fee["tax_rate_id"]) == ("pass_through", None)
    unknown = user_client.post("/api/articles", json={"name": "X", "tax_rate_id": str(new_id())})
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "tax_rate_unknown"
    updated = user_client.put(
        f"/api/articles/{article['id']}", json={"name": "Beratung Senior", "prices": {"CHF": "180"}}
    )
    assert updated.json()["prices"] == {"CHF": "180.00"}
    precise = user_client.post(
        "/api/articles", json={"name": "Schraube", "prices": {"CHF": "0.1234"}}
    )
    assert precise.json()["prices"] == {"CHF": "0.1234"}
    assert user_client.get(f"/api/articles/{precise.json()['id']}").json()["prices"] == {
        "CHF": "0.1234"
    }
    # Without a unit, the first one offered.
    assert updated.json()["unit_id"] == str(factories.unit_id("C62"))
    assert user_client.get("/api/articles", params={"q": "senior"}).json()["total"] == 1
    assert user_client.post(f"/api/articles/{article['id']}/archive").json()["archived"] is True
    assert user_client.get("/api/articles").json()["total"] == 3
    assert user_client.post(f"/api/articles/{article['id']}/restore").json()["archived"] is False
    assert user_client.get(f"/api/articles/{article['id']}").json()["name"] == "Beratung Senior"
    invalid = user_client.post("/api/articles", json={"name": "X", "prices": {"CHF": "1.00001"}})
    assert invalid.status_code == 422


def test_number_sequences(user_client: TestClient) -> None:
    sequences = {s["kind"]: s for s in user_client.get("/api/number-sequences").json()}
    assert sequences["invoice"]["next_number"] == "R20260001"
    assert sequences["invoice"]["next_value"] == 1
    config = {
        "pattern": "RE-{YY}-{NNNNN}",
        "start_value": 1,
        "yearly_reset": True,
        "next_value": 345,
    }
    preview = user_client.post("/api/number-sequences/invoice/preview", json=config)
    assert preview.json() == {"next_number": "RE-26-00345"}
    saved = user_client.put("/api/number-sequences/invoice", json=config)
    assert saved.json()["next_number"] == "RE-26-00345"
    assert saved.json()["next_value"] == 345
    invalid = user_client.put("/api/number-sequences/invoice", json={**config, "pattern": "{NNNN}"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["details"]["pattern"].startswith("a yearly reset needs")


def test_fiscal_year(user_client: TestClient) -> None:
    assert user_client.get("/api/number-sequences/fiscal-year").json() == {"start_month": 1}
    october = {"start_month": 10}
    missing = user_client.put("/api/number-sequences/fiscal-year", json=october)
    assert missing.status_code == 422
    assert missing.json()["error"]["details"] == {
        "fiscal_year_start_month": "please set up the company first"
    }
    body = {"name": "Muster GmbH", "address": ADDRESS, "default_currency": "CHF"}
    assert user_client.put("/api/company", json=body).status_code == 200
    for month in (0, 13):
        invalid = {"start_month": month}
        assert user_client.put("/api/number-sequences/fiscal-year", json=invalid).status_code == 422
    assert user_client.put("/api/number-sequences/fiscal-year", json=october).json() == october
    assert user_client.get("/api/number-sequences/fiscal-year").json() == october
    # Saving the company keeps it.
    assert user_client.put("/api/company", json=body).status_code == 200
    assert user_client.get("/api/number-sequences/fiscal-year").json() == october
    config = {
        "pattern": "{YYYY}{YY+1}-{NNN}",
        "start_value": 1,
        "yearly_reset": True,
        "next_value": 2,
    }
    # 15 January 2026 lies in the fiscal year 2025/26.
    saved = user_client.put("/api/number-sequences/invoice", json=config)
    assert saved.json()["next_number"] == "202526-002"
    assert user_client.get("/api/number-sequences/invoice/next").json() == {
        "number": "202526-002",
        "new_year": False,
        "year_label": "2025/26",
        "start_month": 10,
    }
    later = user_client.get("/api/number-sequences/invoice/next", params={"on": "2026-10-01"})
    assert later.json() == {
        "number": "202627-001",
        "new_year": True,
        "year_label": "2026/27",
        "start_month": 10,
    }
    wrong = user_client.get("/api/number-sequences/invoice/next", params={"on": "2026-13-01"})
    assert wrong.status_code == 422
    unknown = user_client.get("/api/number-sequences/offer/next")
    assert unknown.status_code == 422
    customers = user_client.get("/api/number-sequences/customer/next")
    assert customers.status_code == 422


def test_reference_data(user_client: TestClient) -> None:
    # The units are the company's now (GET /api/units).
    assert user_client.get("/api/reference/units").status_code == 404
    countries = user_client.get("/api/reference/countries").json()
    assert "CH" in countries
    assert "LI" in countries
    assert countries == sorted(countries)


def test_country_profiles(user_client: TestClient) -> None:
    profiles = {p["country"]: p for p in user_client.get("/api/reference/country-profiles").json()}
    assert list(profiles) == ["CH", "LI", "DE", "AT"]
    swiss = profiles["CH"]
    assert swiss["vat_system"] == "swiss"
    assert swiss["vat_area"] == ["CH", "LI"]
    assert swiss["rates"] == {"standard": "8.1", "reduced": "2.6", "special": "3.8"}
    assert swiss["terms"]["de"]["tax_name"] == "MWST"
    assert swiss["terms"]["en"]["special_rate"] == "Accommodation rate"
    assert swiss["payment_codes"] == ["epc_to_eea", "swiss_qr_bill"]
    assert swiss["number_style"] == "apostrophe"
    assert (swiss["default_currency"], swiss["cash_rounding"], swiss["tax_number"]) == (
        "CHF",
        True,
        False,
    )
    german = profiles["DE"]
    assert german["rates"] == {"standard": "19", "reduced": "7", "special": None}
    assert german["terms"]["de"]["vat_number_label"] == "USt-IdNr."
    assert german["terms"]["de"]["special_rate"] is None
    assert (german["payment_codes"], german["tax_number"]) == (["epc"], True)
    assert profiles["AT"]["rates"]["special"] == "13"


@pytest.mark.usefixtures("customer_id")
def test_number_conflicts_point_to_the_number_field(user_client: TestClient) -> None:
    body = {"kind": "company", "company_name": "X", "address": ADDRESS, "number": "7"}
    assert user_client.post("/api/customers", json=body).status_code == 201
    conflict = user_client.post("/api/customers", json=body)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["details"] == {"number": "customer number 7 is already taken"}
    article = {"name": "A", "number": "7"}
    assert user_client.post("/api/articles", json=article).status_code == 201
    assert user_client.post("/api/articles", json=article).json()["error"]["details"] == {
        "number": "article number 7 is already taken",
    }
