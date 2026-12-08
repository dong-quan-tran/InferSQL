import { expect, test } from "@playwright/test";

test("navigates both pages of a 125-row query", async ({ page }) => {
    await page.goto("/");
    const editor = page.getByPlaceholder("Write a query against a registered dataset...");
    await editor.fill([
        "SELECT a.symbol AS a_symbol, b.symbol AS b_symbol, c.symbol AS c_symbol",
        "FROM prices AS a CROSS JOIN prices AS b CROSS JOIN prices AS c",
        "ORDER BY a.symbol, b.symbol, c.symbol",
    ].join("\n"));
    await editor.press("Control+Enter");

    const results = page.locator("section").filter({
        has: page.getByRole("heading", { name: "Latest execute rows" }),
    });
    const previous = results.getByRole("button", { name: "Previous", exact: true });
    const next = results.getByRole("button", { name: "Next", exact: true });
    const rows = results.locator("tbody tr");

    await expect(results.getByText("Rows 1–100 · 3 columns")).toBeVisible();
    await expect(rows).toHaveCount(100);
    await expect(previous).toBeDisabled();
    await expect(next).toBeEnabled();

    await next.click();
    await expect(results.getByText("Rows 101–125 · 3 columns")).toBeVisible();
    await expect(rows).toHaveCount(25);
    await expect(previous).toBeEnabled();
    await expect(next).toBeDisabled();

    await previous.click();
    await expect(results.getByText("Rows 1–100 · 3 columns")).toBeVisible();
    await expect(rows).toHaveCount(100);
    await expect(previous).toBeDisabled();
    await expect(next).toBeEnabled();
});
