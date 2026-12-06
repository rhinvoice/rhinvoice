import { createCustomer, expect, expectAccessible, openApp, post, test, unique } from "./fixtures";

test.describe.configure({ mode: "serial" });

test("currencies: added from the list, used with a VAT rate, hidden and back (ADR 0048)", async ({
  page,
}, testInfo) => {
  test.setTimeout(120_000);
  const suffix = unique(testInfo.project.name);
  await openApp(page, "/settings?tab=currencies", "Einstellungen");
  await expect(page.getByRole("heading", { level: 2, name: "Währungen" })).toBeVisible();
  const list = page.getByRole("list", { name: "Währungen" });
  await expect(list.getByRole("listitem").first()).toContainText("CHF");
  await expect(list.getByRole("listitem").first()).toContainText("Firmenwährung");
  await expectAccessible(page);

  // Dollars from the list of all currencies (hidden by an earlier run, they come back alike).
  await page.getByRole("button", { name: "Aus Liste hinzufügen …" }).click();
  const picker = page.getByRole("dialog", { name: "Währungen hinzufügen" });
  await picker.getByRole("searchbox", { name: "Code oder Name suchen" }).fill("us-dollar");
  await picker.getByRole("checkbox", { name: /US-Dollar/ }).check();
  await expect(picker.getByText("1 ausgewählt")).toBeVisible();
  await expectAccessible(page);
  await picker.getByRole("button", { name: "Hinzufügen" }).click();
  await expect(page.getByText("1 Währung hinzugefügt.")).toBeVisible();
  await expect(list.getByRole("listitem").last()).toContainText("USD");
  await expect(list.getByRole("listitem").last()).toContainText("US-Dollar");

  // A Swiss invoice in dollars may state its VAT in francs as well.
  const customerId = await createCustomer(page, `Dollar ${suffix} Inc.`);
  const draft = await post<{ id: string }>(page, "/api/documents", {
    type: "invoice",
    customer_id: customerId,
    currency: "USD",
    lines: [{ description: "Beratung", quantity: "1", unit_price: "1000" }],
  });
  await page.goto(`/documents/${draft.id}`);
  await page.getByText("Weitere Angaben", { exact: true }).click();
  await expect(page.getByLabel("Währung", { exact: true })).toHaveValue("USD");
  // Another currency keeps the prices typed: the editor asks to check them.
  const checkPrices = page.getByText("Die Preise der Positionen sind noch die bisherigen in USD.", {
    exact: false,
  });
  await page.getByLabel("Währung", { exact: true }).selectOption("EUR");
  await expect(checkPrices).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Geprüft" }).click();
  await expect(checkPrices).toHaveCount(0);
  await page.getByLabel("Währung", { exact: true }).selectOption("USD");
  await page.getByRole("button", { name: "Geprüft" }).click();
  await page.getByText("MWST zusätzlich in CHF angeben").click();
  await page.getByLabel("Kurs: 1 USD in CHF").fill("0.88");
  await page.getByLabel("Datum des Kurses").fill("2026-07-15");
  // 81.00 USD VAT at 0.88 = 71.28 CHF.
  await expect(page.getByText("MWST in der Landeswährung: CHF 71.28")).toBeVisible();
  await expectAccessible(page);

  // In use: removing hides the currency; the draft keeps it.
  await openApp(page, "/settings?tab=currencies", "Einstellungen");
  await page.getByRole("button", { name: "USD entfernen" }).click();
  await expect(page.getByText(/USD ist in Gebrauch und wurde ausgeblendet/)).toBeVisible();
  await expect(list.getByText("USD")).toHaveCount(0);
  await page.goto(`/documents/${draft.id}`);
  await page.getByText("Weitere Angaben", { exact: true }).click();
  await expect(page.getByLabel("Währung", { exact: true })).toHaveValue("USD");
  await expect(
    page.getByLabel("Währung", { exact: true }).getByRole("option", { name: "USD (ausgeblendet)" }),
  ).toHaveCount(1);
});
