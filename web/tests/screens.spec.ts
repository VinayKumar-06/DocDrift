import { test, expect } from "@playwright/test";
for (const width of [375, 1280]) {
  test("screens " + width, async ({ page }) => {
    // Seven image captures share the test budget on a software-rendered runner.
    if (process.env.SHOTS) test.setTimeout(90_000);
    await page.setViewportSize({ width, height: 850 });
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));
    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: "No checks yet" }),
    ).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const shot = async (name: string) => {
      if (process.env.SHOTS)
        await page.screenshot({
          path: process.env.SHOTS + "/" + name + width + ".png",
          fullPage: true,
          animations: "disabled",
        });
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
    };
    const model = page.getByRole("group", { name: /3D DocDrift/ });
    await expect(model).toBeVisible();
    await page.getByRole("button", { name: "Pause motion" }).click();
    await expect(
      page.getByRole("button", { name: "Play motion" }),
    ).toBeVisible();
    await model.press("ArrowRight");
    await model.press("Home");
    await page.getByRole("button", { name: "Reset rotation" }).click();
    await page.getByRole("button", { name: "Play motion" }).click();
    // Freeze the WebGL loop as well as CSS animations during captures.
    await page.getByRole("button", { name: "Pause motion" }).click();
    await expect(
      page.getByRole("button", { name: "Play motion" }),
    ).toBeVisible();
    await page.mouse.move(0, 0);
    if (process.env.SHOTS)
      await page.screenshot({
        path: process.env.SHOTS + "/home" + width + ".jpg",
        animations: "disabled",
        quality: 94,
      });
    await shot("check");
    await page
      .getByLabel("GitHub pull request")
      .fill("https://github.com.evil.org/test/name/pull/1");
    await page.getByRole("button", { name: "Check PR" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await page.keyboard.press("Control+k");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    for (const [name, heading] of [
      ["History", "Check history"],
      ["Action setup", "Review every pull request"],
      ["Models", "Connect a model"],
      ["Check", "Keep docs in sync."],
    ]) {
      await page
        .getByRole("navigation")
        .getByText(name, { exact: true })
        .click();
      await expect(
        page.getByRole("heading", { level: 1, name: heading }),
      ).toBeVisible();
      if (name === "Check")
        await expect(
          page.getByRole("button", { name: "Play motion" }),
        ).toBeVisible();
      await shot(name.replace(" ", ""));
    }
    await page.getByLabel("Toggle theme").click();
    await shot("alternate-theme");
    expect(errors).toEqual([]);
  });
}
