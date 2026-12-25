import { test, expect } from "@playwright/test";
test("add, edit and remove guests without a file", async ({ page }) => {
  let running = false;
  await page.route("**/api/status", (r) =>
    r.fulfill({
      json: {
        linked: true,
        running,
        history: {},
        waiting: {},
        today: 0,
        note: "Test",
      },
    }),
  );
  await page.goto("/");
  await page.getByText("New here?", { exact: false }).click();
  await page.getByLabel("Username").fill("guests" + Date.now());
  await page.getByLabel("Password").fill("testonly1234");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Sender label").fill("Friends");
  await page.getByLabel("WhatsApp number").fill("+12025550120");
  await page.getByRole("button", { name: "Add sender" }).click();

  const names = page.getByLabel("Preview guest").locator("option");
  const form = page.locator("dialog[open]");
  const add = page.getByRole("button", { name: "Add guests" });
  const save = form.getByRole("button", { name: "Save guest", exact: true });
  await expect(names).toHaveCount(4);
  await expect(page.getByTitle("Edit guest")).toHaveCount(0);

  // Cancelling keeps the samples. The first real guest replaces them.
  await add.click();
  await form.getByRole("button", { name: "Cancel" }).click();
  await expect(names).toHaveCount(4);
  await add.click();
  const cell = (column: string, row: number) =>
    form.getByLabel(column + ", row " + row, { exact: true });
  const saveAll = form.getByRole("button", { name: "Save guests" });
  const problem = form.getByRole("alert");
  await saveAll.click();
  await expect(problem).toContainText("at least one guest");
  await cell("Name", 1).fill("  Priya Shah ");
  await cell("Phone", 1).fill("123");
  await saveAll.click();
  await expect(problem).toContainText("Row 1: enter a valid phone number");
  await cell("Phone", 1).fill("+12025550123");
  await saveAll.click();
  await expect(names).toHaveText(["Priya Shah"]);
  await expect(
    page.getByRole("button", { name: "Remove guest" }),
  ).toBeDisabled();

  // A typed list is only discarded after confirming.
  await add.click();
  await cell("Name", 1).fill("Lost");
  page.once("dialog", (d) => d.dismiss());
  await page.keyboard.press("Escape");
  await expect(cell("Name", 1)).toHaveValue("Lost");
  page.once("dialog", (d) => d.accept());
  await form.getByRole("button", { name: "Cancel" }).click();
  await expect(form).toHaveCount(0);

  // Several guests in one go. Blank rows are skipped, and typing in the last
  // row adds another. Nothing is saved until every filled row is valid.
  await add.click();
  await expect(form.locator("tbody tr")).toHaveCount(3);
  await cell("Name", 1).fill("Raj");
  await cell("Phone", 1).fill("+1 202 555 0123");
  await cell("Name", 3).fill("Mira");
  await expect(form.locator("tbody tr")).toHaveCount(4);
  await form.getByRole("button", { name: "Add row" }).click();
  await expect(form.locator("tbody tr")).toHaveCount(5);
  await saveAll.click();
  await expect(problem).toContainText("Row 1: Priya Shah already has");
  await cell("Phone", 1).fill("+12025550124");
  await saveAll.click();
  await expect(problem).toContainText("Row 3: enter a valid phone number");
  await cell("Phone", 3).fill("+12025550124");
  await saveAll.click();
  await expect(problem).toContainText("Row 3: Raj already has");
  await cell("Phone", 3).fill("+12025550125");
  await cell("City", 5).fill("Surat");
  await saveAll.click();
  await expect(problem).toContainText("Row 5: enter a name");
  await cell("Name", 5).fill("Dev");
  await cell("Phone", 5).fill("+12025550126");
  await page.screenshot({ path: "test-results/guest-add.png" });
  await saveAll.click();
  await expect(names).toHaveText(["Priya Shah", "Raj", "Mira", "Dev"]);
  await expect(page.getByLabel("Preview guest")).toHaveValue("1");

  for (const guest of ["Mira", "Dev"]) {
    await page.getByLabel("Preview guest").selectOption(guest);
    page.once("dialog", (d) => d.accept());
    await page.getByTitle("Remove guest").click();
  }
  await expect(names).toHaveText(["Priya Shah", "Raj"]);

  await page.getByTitle("Edit guest").click();
  await expect(form.getByLabel("Name")).toHaveValue("Raj");
  await form.getByLabel("Name").fill("Raj Patel");
  await form.getByLabel("City").fill("Surat");
  await form.getByLabel("Phone").fill("+12025550123");
  await save.click();
  await expect(problem).toContainText("Priya Shah already has");
  await form.getByLabel("Phone").fill("+12025550124");
  await save.click();
  await expect(names).toHaveText(["Priya Shah", "Raj Patel"]);
  await expect(page.locator(".senderbar .activity")).toHaveText("Saved");
  await page.reload();
  await expect(names).toHaveText(["Priya Shah", "Raj Patel"]);

  // Remove the last row while it is selected for sending.
  await page.locator("nav button").last().click();
  const rows = page.locator(".recipient");
  await page.getByText("Select next 15").click();
  await expect(page.getByText("Review 2 selected")).toBeVisible();
  page.once("dialog", (d) => d.dismiss());
  await page.getByRole("button", { name: "Remove Raj Patel" }).click();
  await expect(rows).toHaveCount(2);
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Remove Raj Patel" }).click();
  await expect(rows).toHaveCount(1);
  await expect(page.getByText("Review 0 selected")).toBeVisible();
  await page.getByRole("button", { name: "Edit Priya Shah" }).click();
  await form.getByLabel("Name").fill("Priya");
  await page.screenshot({ path: "test-results/guest-form.png" });
  await save.click();
  await expect(rows).toContainText("Priya");
  await page.screenshot({ path: "test-results/guests.png" });

  running = true;
  await expect(add).toBeDisabled();
  await expect(page.getByRole("button", { name: "Edit Priya" })).toBeDisabled();
});
