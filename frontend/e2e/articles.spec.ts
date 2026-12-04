import { expect, expectAccessible, openApp, post, test, unique, unitId } from "./fixtures";

test("create an article with prices and find it", async ({ page, isMobile }, testInfo) => {
  const suffix = unique(testInfo.project.name);
  const name = `Beratung ${suffix}`;
  // The list offers a new article (not a new customer).
  await openApp(page, "/articles", "Artikel");
  await page
    .getByRole("link", { name: /^Neuer Artikel/ })
    .first()
    .click();
  await expect(page.getByRole("heading", { level: 1, name: "Neuer Artikel" })).toBeVisible();
  await page.getByLabel("Bezeichnung").fill(name);
  await page.getByLabel("Beschreibung").fill("Stundenansatz Senior");
  await page.getByLabel("Einheit").selectOption({ label: "Std." });
  await page.getByLabel("Preis in CHF").fill("1’234.5");
  // Other currencies only on demand (ADR 0048, variant 3B).
  await expect(page.getByRole("textbox", { name: "Preis in EUR" })).toHaveCount(0);
  await page.getByRole("button", { name: "Preis in EUR hinzufügen" }).click();
  await expect(page.getByRole("textbox", { name: "Preis in EUR" })).toBeFocused();
  await page.getByRole("textbox", { name: "Preis in EUR" }).fill("1,2345");
  await page.getByRole("textbox", { name: "Preis in EUR" }).blur();
  await page.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByText(`Artikel «${name}» angelegt.`)).toBeVisible();
  await expect(page.getByLabel("Preis in CHF")).toHaveValue("1234.50");
  await expect(page.getByRole("textbox", { name: "Preis in EUR" })).toHaveValue("1.2345");

  await openApp(page, `/articles?q=${encodeURIComponent(name)}`, "Artikel");
  const row = page.getByRole("row").filter({ hasText: name });
  // Intl output differs between ICU versions (’ or '), so compare normalised text.
  const text = (await row.innerText()).replace(/[\u2019']/g, "'").replace(/\s+/g, " ");
  expect(text).toContain("CHF 1'234.50");
  // The EUR column is hidden on phones to keep the list readable.
  if (!isMobile) expect(text).toContain("EUR 1.2345");
  await expectAccessible(page);
});

test("article prices are validated", async ({ page }) => {
  await openApp(page, "/articles/new", "Neuer Artikel");
  await page.getByLabel("Bezeichnung").fill("Kabel");
  await page.getByLabel("Preis in CHF").fill("abc");
  await page.getByLabel("Preis in CHF").blur();
  await expect(page.getByText("Bitte geben Sie eine Zahl ein, z. B. 12.50.")).toBeVisible();
  await page.getByLabel("Preis in CHF").fill("1.23456");
  await page.getByLabel("Preis in CHF").blur();
  await expect(page.getByText("Höchstens 4 Nachkommastellen.")).toBeVisible();
  await expectAccessible(page);
});

test("an article is duplicated", async ({ page }, testInfo) => {
  const suffix = unique(testInfo.project.name);
  const name = `Kopierartikel ${suffix}`;
  const article = await post<{ id: string; number: string }>(page, "/api/articles", {
    name,
    description: "Montage vor Ort",
    unit_id: await unitId(page, "HUR"),
    prices: { CHF: "120" },
  });
  await openApp(page, `/articles/${article.id}`, name);
  await page.getByRole("link", { name: "Duplizieren", exact: true }).click();

  // Everything but the number is copied; saving takes the next number.
  await expect(page.getByRole("heading", { level: 1, name: "Neuer Artikel" })).toBeVisible();
  await expect(page.getByText(`Kopie von «${name}».`)).toBeVisible();
  await expect(page.getByLabel("Bezeichnung")).toHaveValue(name);
  await expect(page.getByLabel("Beschreibung")).toHaveValue("Montage vor Ort");
  await expect(page.getByLabel("Artikelnummer")).toHaveValue("");
  await expect(page.getByLabel("Preis in CHF")).toHaveValue("120.00");
  await expectAccessible(page);

  await page.getByLabel("Bezeichnung").fill(`${name} gross`);
  await page.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByText(`Artikel «${name} gross» angelegt.`)).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: `${name} gross` })).toBeVisible();
  await expect(page.getByLabel("Artikelnummer")).not.toHaveValue(article.number);
});
