import {
  createCustomer,
  expect,
  expectAccessible,
  openApp,
  post,
  test,
  unique,
  unitId,
} from "./fixtures";

interface Document {
  readonly id: string;
  readonly number: string;
}

test("an invoice is delivered in two parts, each with its delivery note", async ({
  page,
  isMobile,
}, testInfo) => {
  test.setTimeout(90_000);
  const suffix = unique(testInfo.project.name);
  const customerId = await createCustomer(page, `Lieferung ${suffix} AG`);
  const draft = await post<Document>(page, "/api/documents", {
    type: "invoice",
    customer_id: customerId,
    subject: "Möbel",
    lines: [
      { kind: "text", description: "Esszimmer" },
      {
        description: "Stuhl Eiche",
        quantity: "6",
        unit_id: await unitId(page, "C62"),
        unit_price: "180",
      },
      {
        description: "Tisch Eiche",
        quantity: "1",
        unit_id: await unitId(page, "C62"),
        unit_price: "1400",
      },
    ],
  });
  const invoice = await post<Document>(page, `/api/documents/${draft.id}/issue`, {});
  await openApp(page, `/documents/${invoice.id}`, `Rechnung ${invoice.number}`);

  // The menu of the invoice drafts a delivery note of the chosen items, without amounts.
  await page.getByRole("button", { name: "Weitere Aktionen" }).click();
  await page.getByRole("menuitem", { name: "Lieferschein erstellen …" }).click();
  const dialog = page.getByRole("dialog", { name: "Positionen für den Lieferschein" });
  await expect(dialog.getByRole("checkbox", { name: /Stuhl Eiche/ })).toBeChecked();
  await expect(dialog.getByRole("checkbox", { name: /Tisch Eiche/ })).toBeChecked();
  await expect(dialog.getByText("6 Stk. von 6 Stk. offen")).toBeVisible();
  await expect(dialog.getByText(/CHF/)).toHaveCount(0);
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Lieferschein erstellen" }).click();

  // The editor shows quantities only; four of the six chairs go first.
  await expect(
    page.getByRole("heading", { level: 1, name: "Lieferschein (Entwurf)" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Ändern", exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Fällig am")).toHaveCount(0);
  await page.getByRole("button", { name: /^Position 1 bearbeiten/ }).click();
  await expect(page.locator("#lines-1-unit_price")).toHaveCount(0);
  await page.locator("#lines-1-quantity").fill("4");
  await page.getByRole("button", { name: "Übernehmen" }).click();
  await expect(page.getByRole("button", { name: /^Position 1 bearbeiten/ })).toContainText(
    "Bestellt: 6 Stk.",
  );
  if (isMobile) await page.getByRole("button", { name: "Vorschau" }).click();
  const paper = page.frameLocator('iframe[title="Vorschau: Lieferschein"]');
  await expect(paper.getByRole("heading", { level: 1 })).toHaveText("Lieferschein");
  await expect(paper.getByText(`Zur Rechnung ${invoice.number} vom`)).toBeVisible();
  await expect(paper.locator(".outstanding")).toContainText("Folgt mit separater Lieferung");
  await expect(paper.locator(".outstanding li")).toHaveText(["2 Stk. Stuhl Eiche"]);
  await expect(paper.getByText(/CHF/)).toHaveCount(0);
  if (isMobile) await page.getByRole("button", { name: "Bearbeiten" }).click();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Erstellen", exact: true }).click();
  await page
    .getByRole("alertdialog", { name: "Lieferschein erstellen?" })
    .getByRole("button", { name: "Erstellen" })
    .click();
  const heading = page.getByRole("heading", { level: 1, name: /^Lieferschein L\d+$/ });
  await expect(heading).toBeVisible();
  const first = (await heading.textContent())?.replace("Lieferschein ", "") ?? "";

  // The invoice links it and offers the rest: the two chairs.
  await page.getByRole("link", { name: "Ursprungsdokument öffnen" }).click();
  await page.getByRole("button", { name: "1 Lieferschein" }).click();
  await expect(page.getByRole("menuitem", { name: new RegExp(first) })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Weitere Aktionen" }).click();
  await page.getByRole("menuitem", { name: "Lieferschein erstellen …" }).click();
  await expect(dialog.getByRole("checkbox", { name: /Stuhl Eiche/ })).toBeChecked();
  await expect(dialog.getByRole("checkbox", { name: /Tisch Eiche/ })).not.toBeChecked();
  await expect(dialog.getByText("2 Stk. von 6 Stk. offen")).toBeVisible();
  await expect(dialog.getByText("Geliefert")).toBeVisible();
  await dialog.getByRole("button", { name: "Abbrechen" }).click();

  // The invoices list it under the number, and in the view of delivery notes.
  await openApp(page, "/invoices", "Rechnungen");
  const row = page.getByRole("row").filter({ hasText: invoice.number });
  await row.getByRole("button", { name: "1 Lieferschein" }).click();
  await page.getByRole("menuitem", { name: new RegExp(first) }).click();
  await expect(heading).toBeVisible();
  // Back from a delivery note leads to the view that lists it.
  await page.getByRole("link", { name: "Lieferscheine", exact: true }).click();
  await expect(page).toHaveURL(/view=delivery_notes/);
  await expect(page.getByRole("button", { name: "Lieferscheine", pressed: true })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: first })).toContainText(
    `Zu ${invoice.number}`,
  );
  await expectAccessible(page);
});
