"""The currencies an installation offers, and foreign-currency invoices, over the API (ADR 0048)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.api.test_masterdata_api import ADDRESS

type Json = dict[str, Any]

GERMAN_ADDRESS = {
    "street": "Hauptstraße",
    "house_number": "7",
    "postal_code": "10115",
    "city": "Berlin",
    "country": "DE",
}


def error(response: Any) -> tuple[int, str]:  # noqa: ANN401 - a test client response
    return response.status_code, response.json()["error"]["code"]


def codes(client: TestClient) -> list[str]:
    return [entry["code"] for entry in client.get("/api/currencies").json()]


def test_currencies_need_a_login(client: TestClient) -> None:
    for method, path in (
        ("GET", "/api/currencies"),
        ("POST", "/api/currencies"),
        ("GET", "/api/currencies/codes"),
        ("PUT", "/api/currencies/order"),
        ("POST", "/api/currencies/USD/remove"),
    ):
        assert client.request(method, path).status_code == 401, path


def test_every_installation_offers_francs_and_euros(user_client: TestClient) -> None:
    assert user_client.get("/api/currencies").json() == [
        {
            "code": code,
            "hidden": False,
            "in_use": False,
            "company_currency": False,
            "minor_units": 2,
        }
        for code in ("CHF", "EUR")
    ]
    listed = user_client.get("/api/currencies/codes").json()
    assert len(listed) == 148
    assert {"code": "JPY", "name": "Yen", "minor_units": 0} in listed
    # Three decimals do not fit EN 16931, funds and gold are no invoice currencies.
    assert not {"KWD", "CHE", "XAU"} & {entry["code"] for entry in listed}


def test_currencies_are_added_sorted_and_removed(user_client: TestClient) -> None:
    added = user_client.post("/api/currencies", json={"codes": ["USD", "JPY", "EUR"]})
    assert added.status_code == 200, added.text
    assert [entry["code"] for entry in added.json()] == ["CHF", "EUR", "USD", "JPY"]
    assert added.json()[3]["minor_units"] == 0
    order = ["JPY", "CHF", "EUR", "USD"]
    assert [
        entry["code"]
        for entry in user_client.put("/api/currencies/order", json={"codes": order}).json()
    ] == order
    assert user_client.post("/api/currencies/JPY/remove").json() == {"removal": "deleted"}
    assert codes(user_client) == ["CHF", "EUR", "USD"]


def test_refused_currencies_say_why(user_client: TestClient) -> None:
    assert user_client.post("/api/currencies", json={"codes": ["XYZ"]}).status_code == 422
    assert user_client.post("/api/currencies", json={"codes": [840]}).status_code == 422
    assert user_client.post("/api/currencies", json={"codes": []}).status_code == 422
    assert error(user_client.put("/api/currencies/order", json={"codes": ["EUR"]})) == (
        422,
        "currency_order_incomplete",
    )
    assert error(user_client.post("/api/currencies/USD/remove")) == (404, "currency_not_offered")
    assert user_client.post("/api/currencies/usd/remove").status_code == 422
    company = {"name": "Muster GmbH", "address": ADDRESS, "default_currency": "CHF"}
    assert user_client.put("/api/company", json=company).status_code == 200
    assert error(user_client.post("/api/currencies/CHF/remove")) == (409, "currency_of_company")
    # Only offered currencies can be chosen.
    unknown = {**company, "default_currency": "USD"}
    assert error(user_client.put("/api/company", json=unknown)) == (422, "currency_not_offered")


def test_a_currency_in_use_is_hidden_and_comes_back(user_client: TestClient) -> None:
    user_client.post("/api/currencies", json={"codes": ["GBP"]})
    customer = {
        "kind": "company",
        "company_name": "Example Ltd",
        "address": {**ADDRESS, "country": "GB"},
        "default_currency": "GBP",
    }
    created = user_client.post("/api/customers", json=customer)
    assert created.status_code == 201, created.text
    assert user_client.post("/api/currencies/GBP/remove").json() == {"removal": "hidden"}
    pound = user_client.get("/api/currencies").json()[-1]
    assert (pound["code"], pound["hidden"], pound["in_use"]) == ("GBP", True, True)
    # The customer keeps it; a new one cannot choose it.
    changed = user_client.put(
        f"/api/customers/{created.json()['id']}", json={**customer, "company_name": "Ex Ltd"}
    )
    assert changed.status_code == 200, changed.text
    assert error(user_client.post("/api/customers", json=customer)) == (422, "currency_hidden")
    shown = user_client.post("/api/currencies", json={"codes": ["GBP"]}).json()
    assert shown[-1]["hidden"] is False


def test_a_german_invoice_in_dollars_states_its_vat_in_euros(user_client: TestClient) -> None:
    user_client.post("/api/currencies", json={"codes": ["USD"]})
    company = {
        "name": "Beispiel GmbH",
        "address": GERMAN_ADDRESS,
        "default_currency": "EUR",
        "vat_number": "DE123456789",
        "tax_number": "27/123/45678",
    }
    assert user_client.put("/api/company", json=company).status_code == 200
    account = {
        "currency": "USD",
        "bank_name": "Musterbank",
        "holder": "Beispiel GmbH",
        "iban": "DE89370400440532013000",
    }
    assert user_client.post("/api/bank-accounts", json=account).status_code == 201
    customer = {"kind": "company", "company_name": "Kunde GmbH", "address": GERMAN_ADDRESS}
    customer_id = user_client.post("/api/customers", json=customer).json()["id"]
    line = {"kind": "item", "description": "Beratung", "quantity": "10", "unit_price": "100"}
    draft = {"customer_id": customer_id, "currency": "USD", "lines": [line]}
    created = user_client.post("/api/documents", json={**draft, "type": "invoice"})
    assert created.status_code == 201, created.text
    document = created.json()
    assert (document["vat_conversion"], document["converted_vat"]) == (None, None)
    profiles = user_client.get("/api/reference/country-profiles").json()
    profile = next(entry for entry in profiles if entry["country"] == "DE")
    assert profile["vat_conversion"] == {
        "required": True,
        "sources": ["monthly", "daily"],
        "quote": "foreign_per_home",
    }
    refused = user_client.post(f"/api/documents/{document['id']}/issue")
    assert error(refused) == (422, "vat_conversion_missing")
    rate = {"rate": "1.083", "source": "monthly", "rate_date": "2026-07-15"}
    changed = user_client.put(
        f"/api/documents/{document['id']}", json={**draft, "vat_conversion": rate}
    ).json()
    # 190.00 USD / 1.083 = 175.44 EUR; a monthly rate is the month's.
    assert changed["vat_conversion"] == {**rate, "rate_date": "2026-07-01"}
    assert changed["converted_vat"] == {
        "currency": "EUR",
        "groups": [{"rate": "19", "tax": "175.44"}],
        "total": "175.44",
    }
    preview = user_client.post(
        "/api/documents/preview", json={**draft, "type": "invoice", "vat_conversion": rate}
    ).json()
    assert preview["converted_vat"] == changed["converted_vat"]
    assert "vat_conversion_missing" not in preview["issue_blockers"]
    missing = user_client.post("/api/documents/preview", json={**draft, "type": "invoice"}).json()
    assert (missing["converted_vat"], missing["issue_blockers"][-1]) == (
        None,
        "vat_conversion_missing",
    )
    ecb = {**rate, "source": "ecb"}
    assert error(
        user_client.put(f"/api/documents/{document['id']}", json={**draft, "vat_conversion": ecb})
    ) == (422, "vat_rate_source")
