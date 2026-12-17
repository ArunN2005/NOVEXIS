import { Round } from "./round.js";
const $ = (id) => document.getElementById(id),
  modal = $("modal"),
  content = $("content");
let comparison,
  scene,
  mode = "standard",
  state = "home",
  round,
  player,
  start,
  last,
  muted = false,
  audio,
  runId,
  refresh,
  idle,
  previousTap = 0;
const arrow = '<svg><use href="#arrow"/></svg>';
function tone(hz, len = 0.08, vol = 0.07) {
  if (muted || !window.AudioContext) return;
  audio ??= new AudioContext();
  const osc = audio.createOscillator(),
    gain = audio.createGain();
  osc.frequency.value = hz;
  gain.gain.value = vol;
  gain.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + len);
  osc.connect(gain);
  gain.connect(audio.destination);
  osc.start();
  osc.stop(audio.currentTime + len);
}
$("sound").onclick = () => {
  $("sound").classList.toggle("off", (muted = !muted));
  tone(600);
};
$("full").onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {
    $("full").hidden = true;
  }
};
if (!document.fullscreenEnabled) $("full").hidden = true;
const modes = [...document.querySelectorAll("[data-mode]")];
function select(m) {
  mode = m;
  for (let el of modes) el.setAttribute("aria-pressed", el.dataset.mode === m);
}
for (let el of modes)
  el.onclick = () => {
    select(el.dataset.mode);
    tone(390);
  };
const title = (m) => (m === "standard" ? "Standard bed" : "NOVEXIS liner");
function popup(html) {
  content.innerHTML = html;
  if (!modal.open) modal.showModal();
  clearTimeout(idle);
  idle = setTimeout(home, 90000);
}
function home() {
  clearInterval(refresh);
  clearTimeout(idle);
  modal.close();
  state = "home";
  $("intro").hidden = $("setup").hidden = $("board").hidden = false;
  $("hud").hidden = $("controls").hidden = true;
  scene?.reset();
}
$("close").onclick = home;
modal.oncancel = (e) => {
  e.preventDefault();
  home();
};
$("start").onclick = () => {
  tone(480);
  state = "name";
  popup(
    "<small>" +
      title(mode).toUpperCase() +
      '</small><h2>READY TO ROLL?</h2><p>Keep tapping to raise the bed. Empty one truck in 15 seconds. The last dirt sticks hardest. Clear it early for a time bonus!</p><form><label for="name">Leaderboard nickname (optional)</label><input maxlength="16" id="name" autocomplete="off" placeholder="Guest driver"><button class="action">LET’S GO ' +
      arrow +
      "</button></form>",
  );
  content.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    player =
      $("name").value.trim() ||
      "Driver " + Math.floor(1000 + Math.random() * 9000);
    modal.close();
    clearTimeout(idle);
    idle = setTimeout(home, 60000);
    state = "ready";
    runId = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
    round = new Round(mode);
    comparison = new Round(mode === "standard" ? "novexis" : "standard");
    $("hud").hidden = $("controls").hidden = false;
    $("intro").hidden = $("setup").hidden = $("board").hidden = true;
    $("modeLabel").textContent = title(mode);
    $("tap").textContent = "TAP TO START";
    draw(0);
    tone(520);
  };
};
function draw(t) {
  $("time").textContent = (Math.ceil((15 - t) * 10) / 10).toFixed(1) + "s";
  $("time").style.color = t > 12 ? "#dc4510" : "";
  $("points").textContent = round.score.toLocaleString("en-US");
  $("loads").textContent = round.taps + " taps";
  $("left").textContent = Math.ceil(round.load * 100) + "%";
  $("angle").textContent = Math.round(round.angle) + "°";
  scene.render(round.angle, round.load, true);
}
function press() {
  let now = performance.now();
  if (state === "ready") {
    clearTimeout(idle);
    state = "playing";
    last = start = now;
    previousTap = now - 100;
    $("tap").textContent = "TAP TO TIP";
    requestAnimationFrame(loop);
  }
  if (state !== "playing" || now - previousTap < 45 || now - start >= 15000)
    return;
  advance(now);
  if (!round.load) return;
  previousTap = now;
  round.tap();
  comparison.tap();
  tone(205 + round.angle * 7);
}
$("tap").onpointerdown = (e) => {
  e.preventDefault();
  press();
};
$("tap").onclick = (e) => {
  if (e.detail === 0) press();
};
window.addEventListener("keydown", (e) => {
  if (["playing", "ready"].includes(state) && e.code === "Space") {
    e.preventDefault();
    if (!e.repeat) press();
  }
});
function advance(now) {
  let dt = (now - last) / 1000;
  if (dt <= 0) return;
  last = now;
  let amount = 0;
  while (dt > 0) {
    const step = Math.min(1 / 90, dt);
    amount += round.step(step);
    scene.spill(round.angle, round.load, step);
    comparison.step(step);
    dt -= step;
  }
  if (amount && !round.load) {
    tone(800, 0.24);
    setTimeout(() => tone(1100, 0.24), 90);
  }
}
function loop() {
  if (state !== "playing") return;
  const now = Math.min(performance.now(), start + 15000);
  advance(now);
  draw((now - start) / 1000);
  if (round.load && now < start + 15000) return requestAnimationFrame(loop);
  state = "done";
  tone(460, 0.5);
  const entry = {
    id: runId,
    name: player,
    mode,
    score: round.score,
    taps: round.taps,
  };
  pending.push(entry);
  persist();
  sync().catch(() => {});
  $("tap").textContent = round.load ? "TIME'S UP" : "BED CLEAR!";
  const finished = performance.now();
  let tick = finished;
  function settle(now) {
    scene.spill(round.angle, round.load, Math.max(0, now - tick) / 1000);
    tick = now;
    scene.render(round.angle, round.load, true);
    if (now - finished < 950) requestAnimationFrame(settle);
    else leaderboard(entry);
  }
  requestAnimationFrame(settle);
}
let pending = [];
try {
  pending = JSON.parse(localStorage.getItem("queued") || "[]");
} catch {}
function persist() {
  try {
    localStorage.setItem("queued", JSON.stringify(pending));
  } catch {}
}
let flushing;
async function sync() {
  if (flushing) return flushing;
  flushing = (async () => {
    while (pending.length) {
      const res = await fetch("/scores", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(pending[0]),
      });
      if (!res.ok) throw Error();
      pending.shift();
      persist();
    }
  })();
  try {
    await flushing;
  } finally {
    flushing = null;
  }
}
sync().catch(() => {});
$("board").onclick = () => leaderboard();
function leaderboard(entry) {
  state = "board";
  popup(
    (entry
      ? '<div class="result"><small id="who"></small><h2>' +
        entry.score.toLocaleString("en-US") +
        " POINTS</h2><p>" +
        (round.load
          ? Math.floor(100 * (1 - round.load)) + "% emptied"
          : "Cleared in " + round.elapsed.toFixed(2) + "s") +
        " · " +
        entry.taps +
        " taps · " +
        title(mode) +
        '</p><div class="compare">Same taps · simulated points<div><span>Standard <b>' +
        (mode === "standard" ? entry.score : comparison.score).toLocaleString(
          "en-US",
        ) +
        "</b></span><span>NOVEXIS <b>" +
        (mode === "novexis" ? entry.score : comparison.score).toLocaleString(
          "en-US",
        ) +
        "</b></span></div></div><p>Cactus-inspired grooves help dirt slide off the NOVEXIS liner, reducing carry-back.</p></div>"
      : "") +
      '<h2 class="ranking">LEADERBOARD</h2><div class="filters"><button value="">All</button><button value="standard">Standard</button><button value="novexis">NOVEXIS</button></div><div id="list">Loading…</div><button class="action" id="again">' +
      (entry ? "PLAY AGAIN" : "BACK TO GAME") +
      arrow +
      "</button>",
  );
  if (entry) $("who").textContent = player;
  $("again").onclick = home;
  const buttons = [...content.querySelectorAll(".filters button")],
    list = $("list");
  let filter = "";
  async function show() {
    const m = filter;
    buttons.forEach((b) => b.classList.toggle("chosen", b.value === m));
    try {
      await sync();
      const rows = await (
        await fetch("/scores?mode=" + m + "&id=" + (entry?.id || ""))
      ).json();
      if (filter !== m) return;
      const frag = document.createDocumentFragment();
      for (const row of rows) {
        const el = document.createElement("div");
        if (row.id === entry?.id) {
          el.className = "mine";
          $("who").textContent = entry.name + " · Rank #" + row.rank;
        }
        for (const val of [
          row.rank,
          row.name,
          row.mode === "standard" ? "Standard" : "NOVEXIS",
          row.score.toLocaleString("en-US"),
        ]) {
          const cell = document.createElement("span");
          cell.textContent = val;
          el.append(cell);
        }
        frag.append(el);
      }
      list.replaceChildren(frag);
      if (!rows.length)
        list.textContent = "No scores yet. Set the first record!";
    } catch {
      list.textContent = pending.length
        ? "Offline. Scores queued for retry."
        : "Leaderboard unavailable. Retrying…";
    }
  }
  buttons.forEach(
    (b) =>
      (b.onclick = () => {
        filter = b.value;
        if (entry) $("who").textContent = entry.name;
        show();
      }),
  );
  show();
  refresh = setInterval(show, 5000);
}
window.onresize = () => {
  if (state === "ready") draw(0);
  else if (state === "done") return;
  else if (state !== "playing") scene?.reset();
};
try {
  scene = await import("./scene.js");
  $("start").innerHTML = "START GAME " + arrow;
  $("start").disabled = false;
} catch (err) {
  console.error(err);
  $("start").textContent = "RETRY LOAD";
  $("start").disabled = false;
  $("start").onclick = () => location.reload();
  popup(
    "<h2>TRUCK UNAVAILABLE</h2><p>Check your connection and open the game in a browser with WebGL 2 enabled.</p>",
  );
}

