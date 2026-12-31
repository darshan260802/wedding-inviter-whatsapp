import { test, expect } from "@playwright/test";
test("send without PDF fields, allow blanks, append or replace on import", async ({
  page,
}) => {
  await page.route("**/api/status", (r) =>
    r.fulfill({
      json: {
        linked: true,
        running: false,
        history: {},
        waiting: {},
        today: 0,
        note: "WhatsApp linked",
      },
    }),
  );
  await page.goto("/");
  await page.getByText("New here?", { exact: false }).click();
  await page.getByLabel("Username").fill("import" + Date.now());
  await page.getByLabel("Password").fill("testonly1234");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Sender label").fill("Friends");
  await page.getByLabel("WhatsApp number").fill("+12025550120");
  await page.getByRole("button", { name: "Add sender" }).click();

  const input = page.locator("input[type=file]");
  const load = (text: string) =>
    input.nth(1).setInputFiles({
      name: "guests.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(text),
    });
  const names = page.getByLabel("Preview guest").locator("option");
  const rows = page.locator(".recipient");
  const dialog = page.locator("dialog[open]");

  // Samples are replaced without asking. A new PDF starts without fields.
  await input.nth(0).setInputFiles("sample.pdf");
  await expect(page.getByText("Replace PDF")).toBeVisible();
  await load(
    "Name,Phone,Suffix\nKeyur,+12025550123,& Family\nAyushi,+12025550124,\n,+12025550125,x",
  );
  await expect(names).toHaveText(["Keyur", "Ayushi", "Guest 3"]);
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".box")).toHaveCount(0);

  // A blank detail is left out together with the space before it.
  await page.getByText("Write message").click();
  await page.locator("textarea").fill("Dear {{Name}} {{Suffix}}, welcome");
  await page.getByLabel("Preview guest").selectOption("Ayushi");
  await expect(page.locator(".bubble")).toContainText("Dear Ayushi, welcome");

  await page.locator("nav button").last().click();
  await expect(rows.nth(0)).toContainText("Ready");
  await expect(rows.nth(1)).toContainText("Ready");
  await expect(rows.nth(2)).toContainText("Missing name");
  await expect(page.getByText("This PDF has no fields")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Send now to Ayushi" }),
  ).toBeEnabled();
  await page.getByText("Select next 35").click();
  await expect(page.getByText("Review 2 selected")).toBeEnabled();

  // A placeholder without a column is a mistake in the message, not a blank.
  await page.locator("nav button").nth(1).click();
  await page.locator("textarea").fill("Dear {{Nope}}");
  await page.locator("nav button").last().click();
  await expect(rows.nth(0)).toContainText("Unknown field");
  await page.locator("nav button").nth(1).click();
  await page.locator("textarea").fill("Dear {{Name}}");
  await page.locator("nav button").last().click();

  // Known numbers are skipped even when columns and formats differ.
  const update =
    "Guest name,Mobile,CITY,suffix\nKeyur P,+1 (202) 555-0123,Surat,\nRaj,+12025550126,Rajkot,Ji\nRaj again,+12025550126,,";
  await load(update);
  await expect(dialog).toContainText("1 new guest");
  await expect(dialog).toContainText("2 already in your list or repeated");
  await page.screenshot({ path: "test-results/import.png" });
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(rows).toHaveCount(3);
  await load(update);
  await dialog.getByRole("button", { name: "Add 1 new guest" }).click();
  await expect(rows).toHaveCount(4);
  await expect(rows.nth(0)).toContainText("Keyur");
  await expect(rows.nth(0)).not.toContainText("Keyur P");
  await expect(rows.nth(3)).toContainText("Raj");
  await expect(rows.nth(3)).toContainText("Ready");
  await page.getByRole("button", { name: "Edit Raj" }).click();
  await expect(dialog.getByLabel("Suffix")).toHaveValue("Ji");
  await expect(dialog.getByLabel("CITY")).toHaveValue("Rajkot");
  await dialog.getByRole("button", { name: "Cancel" }).click();

  // The same file has nothing new now, but can still replace the list.
  await load(update);
  await expect(
    dialog.getByRole("button", { name: "No new guests" }),
  ).toBeDisabled();
  await dialog.getByRole("button", { name: "Replace all 4 guests" }).click();
  await expect(names).toHaveText(["Keyur P", "Raj", "Raj again"]);
  await expect(page.locator(".senderbar .activity")).toHaveText("Saved");
});
