import type { Page } from "@playwright/test";

import {
  HEADERS,
  createCustomer,
  expect,
  expectAccessible,
  isoDaysFromToday,
  openApp,
  post,
  test,
  unique,
  unitId,
  waitForToastsToClose,
} from "./fixtures";

test.describe.configure({ mode: "serial" });

const OCTOBER = 10;

async function startMonth(page: Page): Promise<number> {
  const response = await page.request.get("/api/number-sequences/fiscal-year");
  expect(response.ok(), await response.text()).toBe(true);
  return ((await response.json()) as { start_month: number }).start_month;
}

async function newYear(page: Page, on: string): Promise<boolean> {
  const response = await page.request.get("/api/number-sequences/invoice/next", {
    params: { on },
  });
  expect(response.ok(), await response.text()).toBe(true);
  return ((await response.json()) as { new_year: boolean }).new_year;
}

test("the fiscal year begins in the month of the settings; issuing names a new year", async ({
  page,
}, testInfo) => {
  test.setTimeout(90_000);
  const suffix = unique(testInfo.project.name);
  try {
    await openApp(page, "/settings?tab=numbering", "Einstellungen");
    const start = page.getByLabel("Geschäftsjahr beginnt im");
    await expect(start).toHaveValue("1");
    await expect(start.locator("option:checked")).toHaveText("Januar");
    await expect(
      page.getByText(
        "Nummernkreise mit «Jährlich zurücksetzen» beginnen dann wieder von vorne. {YYYY} und {YY} stehen für das Jahr, in dem das Geschäftsjahr beginnt.",
      ),
    ).toBeVisible();
    await start.selectOption({ label: "Oktober" });
    await expect(page.getByText("Beginn des Geschäftsjahrs gespeichert.")).toBeVisible();
    await expect.poll(() => startMonth(page)).toBe(OCTOBER);
    await expect(start).toHaveValue(String(OCTOBER));

    // The pattern of #101 with the following year passes the check and shows in the preview.
    const invoices = page.getByRole("region", { name: "Rechnungen", exact: true });
    const pattern = invoices.getByRole("textbox", { name: "Muster" });
    const saved = await pattern.inputValue();
    await pattern.fill("{YYYY}{YY+1}-{NNN}");
    await expect(invoices.getByText(/^\d{6}-\d{3}$/)).toBeVisible();
    await pattern.fill(saved);
    await pattern.blur();
    await waitForToastsToClose(page);
    await expectAccessible(page);
    await expect(page).toHaveScreenshot("fiscal-year-settings.png", {
      // The next numbers and counters depend on the day and on earlier tests.
      mask: [page.locator("p[aria-live=polite] .font-mono"), page.locator("input[id$=-next]")],
    });

    // A draft dated in a later fiscal year: the issue dialog says what it starts.
    const customerId = await createCustomer(page, `Geschäftsjahr ${suffix} AG`);
    const draft = await post<{ id: string }>(page, "/api/documents", {
      type: "invoice",
      customer_id: customerId,
      issue_date: "2040-10-01",
      lines: [
        {
          description: "Jahresabschluss",
          quantity: "1",
          unit_id: await unitId(page, "HUR"),
          unit_price: "150",
        },
      ],
    });
    try {
      // The global setup issued invoices this year; today starts no new one.
      await expect.poll(() => newYear(page, "2040-10-01")).toBe(true);
      expect(await newYear(page, isoDaysFromToday(0))).toBe(false);
      await page.goto(`/documents/${draft.id}`);
      await expect(
        page.getByRole("heading", { level: 1, name: "Rechnung (Entwurf)" }),
      ).toBeVisible();
      await page.getByRole("button", { name: "Ausstellen" }).click();
      const confirm = page.getByRole("alertdialog", { name: "Rechnung ausstellen?" });
      await expect(
        confirm.getByText(
          "Erste Rechnung im Geschäftsjahr 2040/41. Sie erhält die Nummer R20400001.",
        ),
      ).toBeVisible();
      await expectAccessible(page);
      await expect(confirm).toHaveScreenshot("fiscal-year-issue-dialog.png");
      // Information only: nothing to answer, the dialog asks what it always asks.
      await confirm.getByRole("button", { name: "Abbrechen" }).click();
      await expect(confirm).toBeHidden();
    } finally {
      const removed = await page.request.delete(`/api/documents/${draft.id}`, {
        headers: HEADERS,
      });
      expect(removed.ok(), await removed.text()).toBe(true);
    }
  } finally {
    // Back to the calendar year for the other tests.
    const reset = await page.request.put("/api/number-sequences/fiscal-year", {
      data: { start_month: 1 },
      headers: HEADERS,
    });
    expect(reset.ok(), await reset.text()).toBe(true);
  }
});

test("the counter follows an invoice issued meanwhile; a number in use is named at the counter", async ({
  page,
  isMobile,
}, testInfo) => {
  test.skip(isMobile, "walks the sidebar of the desktop; the form is the same on phones");
  test.setTimeout(60_000);
  const suffix = unique(testInfo.project.name);
  const customer = `Zähler ${suffix} AG`;
  const customerId = await createCustomer(page, customer);
  await post(page, "/api/documents", {
    type: "invoice",
    customer_id: customerId,
    lines: [
      {
        description: "Beratung",
        quantity: "1",
        unit_id: await unitId(page, "HUR"),
        unit_price: "80",
      },
    ],
  });
  await openApp(page, "/settings?tab=numbering", "Einstellungen");
  const invoices = page.getByRole("region", { name: "Rechnungen", exact: true });
  const counter = invoices.getByRole("textbox", { name: "Nächster Zähler" });
  const before = Number(await counter.inputValue());

  // Issue an invoice inside the app, then come back: the counter has moved on.
  await page.getByRole("link", { name: "Rechnungen" }).click();
  await page.getByRole("searchbox", { name: "Dokumente durchsuchen" }).fill(customer);
  await page.getByRole("row").filter({ hasText: customer }).getByRole("link").first().click();
  await page.getByRole("button", { name: "Ausstellen" }).click();
  const confirm = page.getByRole("alertdialog", { name: "Rechnung ausstellen?" });
  await confirm.getByRole("button", { name: "Ausstellen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /^Rechnung \S+$/ })).toBeVisible();
  await waitForToastsToClose(page);
  await page.getByRole("link", { name: "Einstellungen" }).click();
  await page.getByRole("tab", { name: "Nummernkreise" }).click();
  await expect(counter).toHaveValue(String(before + 1));

  // A change saves with the counter of now.
  const reset = invoices.getByRole("switch", { name: "Jährlich zurücksetzen" });
  await reset.click();
  await invoices.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByText("Nummernkreis gespeichert.")).toBeVisible();
  await waitForToastsToClose(page);

  // A counter whose number is taken says so where it is entered.
  await counter.fill(String(before));
  await invoices.getByRole("button", { name: "Speichern" }).click();
  await expect(invoices.getByText("Diese Nummer ist bereits vergeben.")).toBeVisible();
  await expectAccessible(page);

  // As before for the other tests.
  await counter.fill(String(before + 1));
  await reset.click();
  await invoices.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByText("Nummernkreis gespeichert.")).toBeVisible();
});
