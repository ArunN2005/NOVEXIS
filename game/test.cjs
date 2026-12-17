const { chromium } = require("playwright"),
  { spawn } = require("child_process"),
  assert = require("node:assert");
const server = spawn(process.execPath, ["server.js"], {
  env: { ...process.env, PORT: 3181, DB_FILE: ":memory:" },
});
(async () => {
  const b = await chromium.launch({
    channel: "chrome",
    args: ["--enable-unsafe-swiftshader"],
  });
  try {
    const url = "http://127.0.0.1:3181";
    const p = await b.newPage({
      viewport: { width: 1024, height: 768 },
      hasTouch: true,
    });
    p.on("pageerror", console.error);
    await p.goto(url);
    await p.waitForSelector("#start:enabled");
    await p.mouse.move(680, 290);
    await p.mouse.down();
    await p.mouse.move(415, 390);
    await p.mouse.up();
    await p.mouse.wheel(0, -120);
    await p.waitForSelector("#view:visible");
    await p.tap("#view");
    await p.waitForSelector("#view", {state:"hidden"});
    for (let m of ["standard", "novexis"]) {
      await p.tap("[data-mode=" + m + "]");
      await p.tap("#start");
      await p.fill("input", m + " test");
      await p.tap("form button");
      await p.tap("#tap");
      await p.evaluate(() => {
        const btn = document.getElementById("tap");
        let n = 0;
        const tick = setInterval(() => {
          btn.dispatchEvent(new PointerEvent("pointerdown"));
          if (++n === 72) clearInterval(tick);
        }, 190);
      });
      await p.waitForTimeout(2400);
      await p.screenshot({ path: m + ".jpg" });
      await p.waitForSelector(".mine");
      console.log(await p.innerText(".result"), await p.innerText("#list"));
      const score = Number(
        (await p.innerText(".mine span:last-child")).replaceAll(",", ""),
      );
      assert(m === "standard" ? score < 10000 : score > 10000);
      await p.screenshot({ path: "result.jpg" });
      await p.tap("#again");
    }
    const q = await b.newPage();
    await q.goto(url);
    await q.click("#board");
    await q.waitForSelector("#list div");
    assert.equal(await q.locator("#list div").count(), 2);
    await q.click("[value=standard]");
    await q.waitForFunction(
      () => document.querySelectorAll("#list div").length === 1,
    );
    console.log("Cross-browser scores OK");
  } finally {
    await b.close();
    server.kill();
  }
})().catch((e) => {
  console.error(e);
  server.kill();
  process.exitCode = 1;
});

