import { test, expect } from "@playwright/test";
test("design, import, preview and review without sending", async ({ page }) => {
  await page.route("**/api/status", (r) =>
    r.fulfill({
      json: {
        linked: true,
        running: false,
        history: {},
        today: 0,
        note: "Test",
      },
    }),
  );
  await page.goto("/");
  await page.getByText("New here?", { exact: false }).click();
  await page.getByLabel("Username").fill("test" + Date.now());
  await page.getByLabel("Password").fill("testonly1234");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Sender label").fill("Friends");
  await page.getByLabel("WhatsApp number").fill("+12025550120");
  await page.getByRole("button", { name: "Add sender" }).click();

  await expect(page.getByRole("img")).toBeVisible();
  await page.screenshot({ path: "test-results/editor.png" });
  await page.getByTitle("Next guest").click();
  await page.getByText("Write message").click();
  await expect(page.getByRole("img")).toBeVisible();
  await page.getByRole("button", { name: "Design" }).click();
  const input = page.locator("input[type=file]");
  let resume!: () => void;
  const gate = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await page.route("**/api/upload?*", async (route) => {
    await gate;
    await route.continue();
  });
  await input.nth(0).setInputFiles("sample.pdf");
  await expect(
    page.getByRole("status").filter({ hasText: "Uploading PDF" }),
  ).toBeVisible();
  resume();
  await expect(page.locator(".operation")).toHaveCount(0);
  await expect(page.getByText("Replace PDF")).toBeVisible();
  await input.nth(1).setInputFiles({
    name: "test.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "Guest,Mobile\nપ્રિયા,+12025550123\nTest,+12025550123\nBad,123\nSecond,+12025550124",
    ),
  });
  await expect(page.locator(".token").first()).toHaveText("Guest");
  await page.locator(".token").first().click();
  const box = page.locator(".box");
  await expect(box).toBeVisible();
  await page.getByLabel("Font weight").selectOption("700");
  await expect(box).toHaveCSS("font-weight", "700");
  const start = (await box.boundingBox())!;
  await page.mouse.move(start.x + 5, start.y + 5);
  await page.mouse.down();
  await page.mouse.move(start.x + 5, start.y + 45);
  await page.mouse.up();
  expect((await box.boundingBox())!.y).toBeGreaterThan(start.y + 30);
  await page.locator(".box b").hover();
  await page.mouse.down();
  await page.mouse.move(
    start.x + start.width + 30,
    start.y + start.height + 50,
  );
  await page.mouse.up();
  expect((await box.boundingBox())!.width).toBeGreaterThan(start.width);
  await expect(page.locator(".senderbar .activity")).toHaveText("Saved");
  await page.reload();
  await expect(box).toContainText("પ્રિયા");
  await expect(page.getByLabel("Font weight")).toHaveValue("700");
  const download = page.waitForEvent("download");
  await page.getByText("Download all", { exact: false }).click();
  expect((await download).suggestedFilename()).toContain(".zip");
  await page.getByText("Write message").click();
  await page.locator("textarea").fill("નમસ્તે {{Guest}}");
  await expect(page.locator(".bubble")).toContainText("નમસ્તે પ્રિયા");
  await page.locator("textarea").fill("{{btoa(Mobile)}} {{btoa(Guest)}}");
  await expect(page.locator(".bubble")).toContainText(
    "KzEyMDI1NTUwMTIz 4Kqq4KuN4Kqw4Kq/4Kqv4Kq+",
  );
  await page.locator("textarea").fill("{{btoa(Nope)}}");
  await expect(page.locator(".bubble")).toContainText("⚠ Nope");
  await page.locator("textarea").fill("નમસ્તે {{Guest}}");
  const pdfName = page.getByLabel("PDF name");
  await expect(pdfName).toHaveValue("Invitation_{{Guest}}");
  await pdfName.fill("Darshita_Pranshav_");
  await page.locator(".token").first().click();
  await expect(pdfName).toHaveValue("Darshita_Pranshav_{{Guest}}");
  await expect(page.locator(".bubble")).toContainText(
    "Darshita_Pranshav_પ્રિયા.pdf",
  );
  await expect(page.locator("textarea")).toHaveValue("નમસ્તે {{Guest}}");
  const one = page.waitForEvent("download");
  await page.locator(".bubble button").click();
  expect((await one).suggestedFilename()).toBe("Darshita_Pranshav_પ્રિયા.pdf");
  await page.screenshot({ path: "test-results/message.png" });
  await page.locator("textarea").fill("નમસ્તે {{Guest}} {{btoa(Mobile)}}");
  await page.locator("nav button").last().click();
  await expect(page.getByText("Duplicate")).toBeVisible();
  await expect(page.getByText("Invalid phone")).toBeVisible();
  await page.getByText("Select next 15").click();
  await page.getByText("Review 2 selected").click();
  await expect(page.locator("dialog")).toContainText("નમસ્તે પ્રિયા");
  await page.getByText("Cancel").click();
  let payload;
  await page.route("**/api/start", async (route) => {
    payload = route.request().postDataJSON();
    await route.fulfill({
      json: {
        running: false,
        today: 1,
        history: { "+12025550124": "sent" },
        waiting: {},
      },
    });
  });
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Send now to Second" }).click();
  await expect
    .poll(() => payload)
    .toMatchObject({
      immediate: true,
      filename: "Darshita_Pranshav_{{Guest}}",
      rows: [{ Guest: "Second", Mobile: "+12025550124" }],
    });
  await expect(page.getByText("Review 1 selected")).toBeVisible();
});
