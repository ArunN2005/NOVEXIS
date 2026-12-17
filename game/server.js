const http = require("node:http"),
  fs = require("node:fs"),
  { DatabaseSync } = require("node:sqlite");
const db = new DatabaseSync(process.env.DB_FILE || "scores.sqlite");
db.exec(
  "CREATE TABLE IF NOT EXISTS scores(id TEXT PRIMARY KEY,name TEXT,mode TEXT,score INTEGER,taps INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP)",
);
const mime = {
  html: "text/html",
  js: "text/javascript",
  css: "text/css",
  svg: "image/svg+xml",
  jpg: "image/jpeg",
  woff2: "font/woff2",
};
http
  .createServer(async (req, res) => {
    function send(code, obj) {
      res.writeHead(code, {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
      });
      res.end(JSON.stringify(obj));
    }
    try {
      const u = new URL(req.url, "http://localhost");
      if (u.pathname === "/scores") {
        if (req.method === "POST") {
          let body = "";
          for await (let chunk of req) {
            body += chunk;
            if (body.length > 1024) return send(413, {});
          }
          let { id, name, mode, score, taps } = JSON.parse(body);
          if (
            !/^[a-z0-9-]{10,50}$/i.test(id || "") ||
            typeof name !== "string" ||
            !name.trim() ||
            name.length > 16 ||
            !["standard", "novexis"].includes(mode) ||
            !Number.isInteger(score) ||
            score < 0 ||
            score > 50000 ||
            !Number.isInteger(taps) ||
            taps < 0 ||
            taps > 500
          )
            return send(400, {});
          db.prepare(
            "INSERT OR IGNORE INTO scores(id,name,mode,score,taps) VALUES(?,?,?,?,?)",
          ).run(id, name.trim(), mode, score, taps);
        }
        const mode = u.searchParams.get("mode") || "";
        const rows = db
          .prepare(
            "WITH ranked AS (SELECT id,name,mode,score,row_number() OVER (ORDER BY score DESC,rowid) AS rank FROM scores WHERE ?='' OR mode=?) SELECT * FROM ranked WHERE rank<=50 OR id=? ORDER BY rank",
          )
          .all(mode, mode, u.searchParams.get("id") || "");
        return send(200, rows);
      }
      let file = u.pathname === "/" ? "index.html" : u.pathname.slice(1);
      if (
        !/^[\w.-]+$/.test(file) ||
        file.startsWith(".") ||
        !fs.existsSync("public/" + file)
      )
        return send(404, {});
      res.writeHead(200, {
        "Content-Type":
          mime[file.split(".").pop()] || "application/octet-stream",
      });
      fs.createReadStream("public/" + file).pipe(res);
    } catch {
      send(400, {});
    }
  })
  .listen(Number(process.env.PORT || 3177), "0.0.0.0", () => {
    for (const net of Object.values(require("os").networkInterfaces()).flat())
      if (net.family === "IPv4")
        console.log("http://" + net.address + ":" + (process.env.PORT || 3177));
  });
