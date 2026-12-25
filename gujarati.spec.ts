import { test, expect } from "@playwright/test";
test("write guest names in Gujarati and keep corrections", async ({ page }) => {
  await page.route("**/api/status", (r) =>
    r.fulfill({
      json: { linked: true, running: false, history: {}, today: 0, note: "" },
    }),
  );
  await page.goto("/");
  await page.getByText("New here?", { exact: false }).click();
  await page.getByLabel("Username").fill("gujarati" + Date.now());
  await page.getByLabel("Password").fill("testonly1234");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Sender label").fill("Friends");
  await page.getByLabel("WhatsApp number").fill("+12025550120");
  await page.getByRole("button", { name: "Add sender" }).click();

  const form = page.locator("dialog[open]");
  const convert = page.getByRole("button", { name: "Gujarati names" });
  const addGuests = async (guests: string[][]) => {
    await page.getByRole("button", { name: "Add guests" }).click();
    for (const [i, [name, phone]] of guests.entries()) {
      await form.getByLabel("Name, row " + (i + 1), { exact: true }).fill(name);
      await form
        .getByLabel("Phone, row " + (i + 1), { exact: true })
        .fill(phone);
    }
    await form.getByRole("button", { name: "Save guests" }).click();
    await expect(form).toHaveCount(0);
  };
  const result = (name: string) =>
    form.getByLabel("Gujarati for " + name, { exact: true });
  const preview = page.getByLabel("Preview guest");
  const bubble = page.locator(".bubble");

  await expect(convert).toBeDisabled();
  await addGuests([
    ["Hansika Doshi", "+12025550123"],
    ["Raj Shah", "+12025550124"],
  ]);
  await convert.click();
  await expect(result("Hansika Doshi")).toHaveValue("હંસિકા દોશી");
  await expect(result("Raj Shah")).toHaveValue("રાજ શાહ");
  // Pick another offered spelling, or type one.
  await form.getByLabel("Spelling of Hansika").selectOption("હન્સિકા");
  await expect(result("Hansika Doshi")).toHaveValue("હન્સિકા દોશી");
  await result("Raj Shah").fill("રાજુ શાહ");
  await page.screenshot({ path: "test-results/gujarati.png" });
  await form.getByRole("button", { name: "Save names" }).click();
  await expect(form).toHaveCount(0);
  await expect(convert).toBeDisabled();

  // The English column stays, so links that encode it do not change.
  await page.getByText("Write message").click();
  await page
    .locator("textarea")
    .fill("{{Name (Gujarati)}} {{Name}} {{btoa(Name)}}");
  await preview.selectOption("Raj Shah");
  await expect(bubble).toContainText("રાજુ શાહ Raj Shah UmFqIFNoYWg");

  // Later guests reuse corrections, and finished names are not touched.
  await addGuests([["Hansika Raj Patel", "+12025550125"]]);
  await convert.click();
  await expect(form.locator("tbody tr")).toHaveCount(1);
  await expect(result("Hansika Raj Patel")).toHaveValue("હન્સિકા રાજુ પટેલ");
  await form.getByRole("button", { name: "Save names" }).click();
  await expect(bubble).toContainText("હન્સિકા રાજુ પટેલ");
  await expect(page.locator(".senderbar .activity")).toHaveText("Saved");
  await page.reload();
  await page.getByText("Write message").click();
  await expect(bubble).toContainText("હન્સિકા દોશી");

  // Renaming a guest must not leave the old Gujarati name behind.
  await page.getByTitle("Edit guest").click();
  await form.getByLabel("Name", { exact: true }).fill("Mira Doshi");
  await form.getByRole("button", { name: "Save guest", exact: true }).click();
  await expect(bubble).toContainText("⚠ Name (Gujarati)");
  await convert.click();
  await expect(result("Mira Doshi")).toHaveValue("મીરા દોશી");
});
