const { chromium } = require("playwright-core");
const assert = require("node:assert");
const [url, token, id, file] = JSON.parse(
  require("fs").readFileSync(0, "utf8"),
);
(async () => {
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const ctx = await browser.newContext();
    await ctx.addCookies([
      { url, name: "session", value: token, httpOnly: true },
    ]);
    const p = await ctx.newPage();
    p.setDefaultTimeout(90000);
    p.on("response", (r) => {
      if (r.status() >= 400) console.log(r.status(), new URL(r.url()).pathname);
    });
    await p.goto(url + "/rag");
    await p.locator("textarea").fill("Python and Azure");
    await p.getByText("Find candidates").click();
    await p.getByText("Compare matches side by side").click();
    await p.getByRole("link", { name: "View quote" }).first().click();
    await p.waitForURL(/#quote-/);
    assert(await p.locator("blockquote:target, :target blockquote").count());
    await p.getByText("Upload résumé").click();
    await p.locator("dialog input").first().fill(id);
    await p.locator(".people button").first().click();
    await p.locator("input[type=file]").setInputFiles(file);
    await p.getByText("Upload and index").click();
    await p.locator(".success").waitFor();
    await p.locator("textarea").fill("Who has Azure and Docker experience?");
    await p.locator("[name=skills]").fill("Azure");
    await p.getByText("Find candidates").click();
    await p.getByText("100%").waitFor();
    assert(
      (await p.locator("blockquote").allTextContents()).some((s) =>
        s.includes("Docker"),
      ),
    );
    await p.setViewportSize({ width: 375, height: 810 });
    await p.getByText("Job description", { exact: true }).click();
    await p.locator("textarea").fill("Python developer with Java");
    await p.locator("[name=requirements]").fill("Python, Java");
    await p.getByText("Find candidates").click();
    await p.getByText("50%").waitFor();
    await p.getByText("not found").waitFor();
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    console.log("PASS Edge upload, question, citations, JD, mobile layout");
  } finally {
    await browser.close();
  }
})();
