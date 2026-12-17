import { Payload } from "./payload.js";
import * as T from "./three.module.js";
const canvas = document.querySelector("canvas"),
  scene = new T.Scene(),
  cam = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 30),
  renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true });

let yaw,
  elevation,
  zoom,
  pose = [12, 1, false];
function defaultView() {
  yaw = -0.432;
  elevation = 0.21;
  zoom = 1;
}
defaultView();
scene.add(new T.HemisphereLight(0xfffaff, 0xffdfbf, 1.62));
const sun = new T.DirectionalLight(0xfff2de, 2.48);
sun.position.set(-4, 7, 3);
scene.add(sun);
const rim = new T.DirectionalLight(0xd3eeff, 1.6);
rim.position.set(3, 3, -5);
scene.add(rim);
const loader = new T.TextureLoader();
const geometry = Promise.all([mesh(3), mesh(4)]);
const [tex, surface, normal] = await Promise.all(
  [0, 1, 2].map((i) => loader.loadAsync("map" + i + ".jpg")),
);
for (const map of [tex, surface, normal]) {
  map.flipY = false;
  map.anisotropy = Math.min(renderer.capabilities.getMaxAnisotropy(), 8);
}
tex.colorSpace = T.SRGBColorSpace;
const mat = new T.MeshStandardMaterial({
  map: tex,
  metalnessMap: surface,
  metalness: 0.45,
  roughnessMap: surface,
  roughness: 2.1,
  normalMap: normal,
  normalScale: new T.Vector2(0.75, 0.75),
  side: T.DoubleSide,
});
async function mesh(i) {
  const b = await (await fetch("detail" + i + ".bin")).arrayBuffer(),
    n = new Uint32Array(b)[0],
    v = new T.InterleavedBuffer(new Float32Array(b, 4, n * 8), 8),
    g = new T.BufferGeometry();
  for (let [key, size, start] of [
    ["position", 3, 0],
    ["uv", 2, 3],
    ["normal", 3, 5],
  ])
    g.setAttribute(key, new T.InterleavedBufferAttribute(v, size, start));
  g.setIndex(new T.BufferAttribute(new Uint32Array(b, 4 + n * 32), 1));
  return g;
}
const [frame, bed] = (await geometry).map((g) => new T.Mesh(g, mat));
const pivot = new T.Group();
pivot.position.set(0.5, 0.12, 0);
bed.position.copy(pivot.position).negate();
pivot.add(bed);
scene.add(frame, pivot);
const dirt = new Payload(scene);
const shadow = document.createElement("canvas");
shadow.width = shadow.height = 256;
const ctx = shadow.getContext("2d"),
  grad = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
[0.87, 0.76, 0.46, 0].forEach((a, i) =>
  grad.addColorStop([0, 0.48, 0.74, 1][i], "rgba(49,31,18," + a + ")"),
);
ctx.fillStyle = grad;
ctx.fillRect(0, 0, 256, 256);
function shade(x, z, w, h) {
  let plane = new T.Mesh(
    new T.PlaneGeometry(w, h),
    new T.MeshBasicMaterial({
      map: new T.CanvasTexture(shadow),
      transparent: true,
      depthWrite: false,
    }),
  );
  plane.rotation.x = -Math.PI / 2;
  plane.position.set(x, -0.465, z);
  scene.add(plane);
  return plane;
}
const pileShadow = shade(1.32, 0, 1.38, 1.56);
shade(0, 0, 2.9, 1.85);
for (let x of [-0.49, 0.38])
  for (let z of [-0.39, 0.39]) shade(x, z, 0.78, 0.59);
export function render(angle = 12, load = 1, playing = false) {
  pose = [angle, load, playing];
  cam.position
    .set(
      Math.sin(yaw) * Math.cos(elevation),
      Math.sin(elevation),
      Math.cos(yaw) * Math.cos(elevation),
    )
    .multiplyScalar(10);
  cam.lookAt(0, 0, 0);
  if (playing) cam.position.x += 0.28;
  cam.zoom = zoom;
  let w = canvas.clientWidth,
    h = canvas.clientHeight,
    span = Math.max(
      playing ? 3.25 : 2.72,
      ((playing
        ? 2.22 + 0.37 * Math.sin(elevation)
        : 1.68 + 0.93 * Math.max(0, Math.sin(elevation) - 0.21)) *
        w) /
        h,
    ),
    height = (span * h) / w;
  const ratio = Math.min(
    2.25,
    Math.max(devicePixelRatio, playing ? 1.2 : 1.7),
    Math.sqrt(2200000 / (w * h)),
  );
  if (
    renderer.getPixelRatio() !== ratio ||
    canvas.width !== Math.floor(w * renderer.getPixelRatio()) ||
    canvas.height !== Math.floor(h * renderer.getPixelRatio())
  ) {
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
  }
  cam.left = -span * 0.5;
  cam.right = span * 0.5;
  cam.top = height * 0.5 + (playing ? 0.21 : 0.095) * Math.cos(elevation);
  cam.bottom = cam.top - height;
  cam.updateProjectionMatrix();
  pivot.rotation.z = (-angle * Math.PI) / 180;
  pileShadow.material.opacity = Math.min(1, (1 - load) * 3);
  dirt.draw(angle, load);
  renderer.render(scene, cam);
}
render();
export function spill(angle, load, dt) {
  dirt.step(angle, load, dt);
}
export function reset() {
  defaultView();
  hint.hidden = false;
  view.hidden = true;
  dirt.reset();
  render();
}

const pointers = new Map(),
  hint = document.querySelector("#hint"),
  view = document.querySelector("#view");
let queued = false;
function updateView() {
  elevation = T.MathUtils.clamp(elevation, 0.035, 1.32);
  zoom = T.MathUtils.clamp(zoom, 0.76, 2.25);
  hint.hidden = true;
  view.hidden = false;
  if (!queued) {
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      render(...pose);
    });
  }
}
canvas.onpointerdown = (e) => {
  canvas.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, e);
};
function distance() {
  const [a, b] = pointers.values();
  return Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY));
}
canvas.onpointermove = (e) => {
  const old = pointers.get(e.pointerId);
  if (!old) return;
  if (pointers.size === 1) {
    yaw -= ((e.clientX - old.clientX) * 5) / canvas.clientWidth;
    elevation += ((e.clientY - old.clientY) * 2.5) / canvas.clientHeight;
    pointers.set(e.pointerId, e);
  } else {
    const before = distance();
    pointers.set(e.pointerId, e);
    zoom *= distance() / before;
  }
  updateView();
};
canvas.onlostpointercapture =
  canvas.onpointerup =
  canvas.onpointercancel =
    (e) => pointers.delete(e.pointerId);
canvas.addEventListener(
  "wheel",
  (e) => {
    e.preventDefault();
    zoom *= Math.exp(-e.deltaY * (e.deltaMode ? 0.04 : 0.0013));
    updateView();
  },
  { passive: false },
);
view.onclick = () => {
  defaultView();
  render(...pose);
  hint.hidden = false;
  view.hidden = true;
};
view.hidden = true;
