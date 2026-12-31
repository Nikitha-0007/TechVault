const { chromium } = require("playwright-core"),
  assert = require("node:assert");
const [url, token] = JSON.parse(require("fs").readFileSync(0, "utf8"));
(async () => {
  const b = await chromium.launch({ channel: "msedge" });
  try {
    const c = await b.newContext();
    await c.addCookies([
      { name: "session", value: token, url, httpOnly: true },
    ]);
    const p = await c.newPage();
    p.setDefaultTimeout(12000);
    await p.goto(url + "/database");
    await p.getByText("2 of 2 candidates").waitFor();
    await p.getByRole("button", { name: /Missing names/ }).click();
    await p.getByText("0 of 2 candidates").waitFor();
    await p.getByRole("button", { name: /All candidates/ }).click();
    await p.getByText("2 of 2 candidates").waitFor();
    await p.getByLabel("Search candidates").fill("sample@example.invalid");
    await p.getByText("1 of 2 candidates").waitFor();
    await p.getByRole("button", { name: "Sample Person", exact: true }).click();
    await p.getByText("Personal",{exact:true}).click();
    await p.getByLabel("City",{exact:true}).fill("Sample City");
    await p.getByText("Projects",{exact:true}).click();
    await p.locator(".resume6 details[open]").getByText("+ Add entry").click();
    await p.locator(".resume6 fieldset").getByLabel("Name",{exact:true}).fill("Example Project");
    await p.getByLabel("Company", { exact: true }).first().fill("New Company");
    await p.getByText("Save changes").click();
    await p.getByText("New Company", { exact: true }).waitFor();
    await p.reload();
    await p.getByText("New Company", { exact: true }).waitFor();
    await p.getByRole("button", { name: "Sample Person", exact: true }).click();
    await p.getByText("Personal",{exact:true}).click();
    assert.equal(await p.getByLabel("City",{exact:true}).inputValue(),"Sample City");
    await p.getByText("Projects",{exact:true}).click();
    assert.equal(await p.locator(".resume6 fieldset").getByLabel("Name",{exact:true}).inputValue(),"Example Project");
    await p.keyboard.press("Escape");
    await p.setViewportSize({ width: 375, height: 820 });
    await p.waitForTimeout(500);
    assert(
      await p.evaluate(
        () =>
          document.documentElement.scrollWidth <= innerWidth &&
          getComputedStyle(document.querySelector(".scroll")).overflowX ===
            "auto",
      ),
    );
    await p.getByText("Tables", { exact: true }).click();
    await p.getByLabel("Search tables").fill("candidates");
    await p.getByText("public.candidates", { exact: true }).click();
    await p.getByText("email", { exact: true }).first().waitFor();
    console.log("Edge passed");
  } finally {
    await b.close();
  }
})();
