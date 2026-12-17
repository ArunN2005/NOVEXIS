import fs from "node:fs";
let s =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900" preserveAspectRatio="none"><defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#a7d5e2"/><stop offset=".62" stop-color="#fff4d7"/><stop offset="1" stop-color="#dfae6a"/></linearGradient><linearGradient id="sand" x2="0" y2="1"><stop stop-color="#eabe82"/><stop offset=".55" stop-color="#f8d6a0"/><stop offset="1" stop-color="#d69d5f"/></linearGradient><linearGradient id="fade"><stop stop-color="#fff9e9" stop-opacity=".87"/><stop offset=".31" stop-color="#fff8e8" stop-opacity=".65"/><stop offset=".64" stop-color="#fff8e8" stop-opacity="0"/></linearGradient></defs><rect width="1600" height="900" fill="url(#sky)"/><circle cx="1280" cy="276" r="155" fill="#fff9dc"/>';
let seed = 309,
  r = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
function path(d, c) {
  s += '<path d="' + d + '" fill="' + c + '"/>';
}
for (let [x, y, w] of [
  [415, 162, 380],
  [855, 254, 240],
  [1300, 194, 420],
  [1120, 317, 350],
  [25, 345, 450],
]) {
  s +=
    '<g opacity=".62" transform="translate(' +
    x +
    " " +
    y +
    ") scale(" +
    w / 400 +
    ')">';
  path(
    "M0 0L45 -5Q60 -27 92 -18Q128 -77 200 -40Q237 -37 247 -19Q286 -24 306 -9L400 0Z",
    "#fffdf1",
  );
  s += "</g>";
}
for (let k = 0; k < 3; k++) {
  let x = -10,
    y = 400 + k * 64,
    d = "M-10 700",
    c = ["#c9bfaa", "#cda984", "#c28e65"][k];
  while (x < 1650) {
    y += r() * 50 - 24;
    y = Math.max(345 + k * 70, Math.min(454 + k * 60, y));
    d += "L" + (x | 0) + " " + (y | 0);
    x += 10 + r() * 72;
  }
  path(d + "V700Z", c);
}
for (let i = 0; i < 2; i++) {
  s += '<g transform="' + (i ? "translate(1600 0) scale(-1 1)" : "") + '">';
  for (let k = 0; k < 6; k++) {
    let y = 328 + k * 55 + (i ? 0 : 60),
      w = 108 + k * 88 + r() * 72;
    path(
      "M0 " + y + "L" + w + " " + (y + 15) + "l45 90H0Z",
      ["#ae7958", "#b97e55", "#bf875d"][k % 3],
    );
    for (let x = 0; x < w;) {
      let a = 10 + r() * 60,
        b = y + (15 * x) / w;
      path(
        "M" + x + " " + b + "l" + a + " 1 35 75 -" + (a + 10) + " -5Z",
        r() > 0.5 ? "#9e65464d" : "#eeb27955",
      );
      x += a;
    }
    path(
      "M0 " +
        (y - 7) +
        "L" +
        (w - 16) +
        " " +
        (y + 6) +
        "l16 9 -" +
        w +
        " -10Z",
      "#f4c488",
    );
  }
  s += "</g>";
}
s +=
  '<g fill="#77685a" stroke="#77685a" opacity=".8" transform="translate(1310 344)"><path d="M0 210L200 86V100L0 218Z M166 77H244V107H166Z M176 48H213V78H176Z M182 40H208V48H182Z"/><path d="M174 108V232L232 108V260L174 108M65 173V240L83 165V238M195 49V-24M185 46V-8M218 80V58H248V83" fill="none" stroke-width="5"/><path d="M195 -24L238 -14L195 -7Z" fill="#e36221" stroke="none"/></g>';
path("M0 638Q400 612 775 643T1600 620V900H0Z", "url(#sand)");
for (let i = 0; i < 560; i++) {
  let x = r() * 1600,
    y = 652 + r() * 248,
    w = r() ** 4 * 97 + 3;
  path(
    "M" + x + " " + y + "l" + w + " -2 -" + w * 0.66 + " 5Z",
    r() < 0.45 ? "#ffefbc80" : "#a669382b",
  );
}
for (let i = 0; i < 160; i++) {
  let x = r() * 1600,
    y = 640 + r() * 260,
    w = 3 + r() ** 3 * (Math.abs(x - 800) > 624 ? 56 : 15);
  s += '<g transform="translate(' + x + " " + y + ") scale(" + w / 30 + ')">';
  path("M-10 0L25 -4L54 1L10 5Z", "#945f375e");
  path("M0 0L5 -11L18 -17L30 -10L34 1L15 3Z", "#9f6541");
  path("M0 0L5 -11L18 -17L13 -6L15 3Z", "#d49a61");
  path("M13 -6L18 -17L30 -10Z", "#ebb87b");
  s += "</g>";
}
s += '<rect width="1600" height="900" fill="url(#fade)"/></svg>';
fs.writeFileSync("public/quarry.svg", s);
