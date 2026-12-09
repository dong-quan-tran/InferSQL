import { readFile } from "node:fs/promises";
import { expect, test, type Request } from "@playwright/test";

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

    const downloadStarted = page.waitForEvent("download");
    await results.getByRole("button", { name: "Export all results" }).click();
    const download = await downloadStarted;
    const csv = await readFile(await download.path(), "utf8");
    const symbols = ["AAPL", "AMZN", "GOOGL", "MSFT", "NVDA"];
    const expected = symbols.flatMap((a) => symbols.flatMap((b) => symbols.map((c) => [a, b, c].join(","))));
    expect(csv.trimEnd().split(/\r?\n/)).toEqual(["a_symbol,b_symbol,c_symbol", ...expected]);

    await previous.click();
    await expect(results.getByText("Rows 1–100 · 3 columns")).toBeVisible();
    await expect(rows).toHaveCount(100);
    await expect(previous).toBeDisabled();
    await expect(next).toBeEnabled();
});

test("keeps the newer result when an older query finishes last", async ({ page }) => {
    const olderSql = "SELECT symbol FROM prices WHERE symbol = 'AAPL'";
    const newerSql = "SELECT symbol FROM prices WHERE symbol = 'MSFT'";
    const isOlder = (request: Request) =>
        request.url().includes("/query/execute?") &&
        request.method() === "POST" && request.postDataJSON().sql === olderSql;
    const olderGate = Promise.withResolvers<void>();

    await page.route("**/query/execute?*", async (route) => {
        if (isOlder(route.request())) await olderGate.promise;
        await route.continue();
    });

    await page.goto("/");
    const editor = page.getByPlaceholder("Write a query against a registered dataset...");
    const results = page.locator("section").filter({
        has: page.getByRole("heading", { name: "Latest execute rows" }),
    });
    try {
        await editor.fill(olderSql);
        const olderStarted = page.waitForRequest(isOlder);
        await editor.press("Control+Enter");
        await olderStarted;
        await editor.fill(newerSql);
        await editor.press("Control+Enter");
        await expect(results.getByRole("cell", { name: "MSFT", exact: true })).toBeVisible();

        const olderResponse = page.waitForResponse((response) => isOlder(response.request()));
        olderGate.resolve();
        await (await olderResponse).finished();
        await page.evaluate(() => new Promise<void>((resolve) => {
            requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
        }));
        await expect(results.getByRole("cell", { name: "MSFT", exact: true })).toBeVisible();
        await expect(results.getByRole("cell", { name: "AAPL", exact: true })).toHaveCount(0);
    } finally {
        olderGate.resolve();
    }
});
