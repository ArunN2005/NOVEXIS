import * as T from "./three.module.js";

// Heights sampled along the inside of the supplied dump bed.
const floor = (x) =>
  0.061 +
  0.156 * x +
  0.105 * Math.max(0, x - 0.25) +
  0.055 * Math.max(0, x - 0.72);
const lip = 0.947,
  ground = -0.465,
  count = 1800;
const clamp = (x, min, max) => Math.max(min, Math.min(max, x));

export class Payload {
  constructor(scene) {
    let seed = 1234;
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    this.mesh = new T.InstancedMesh(
      new T.DodecahedronGeometry(1),
      new T.MeshStandardMaterial({ flatShading: true }),
      count,
    );
    this.mesh.frustumCulled = false;
    this.mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
    scene.add(this.mesh);
    this.body = new T.Object3D();
    this.grains = [];
    for (let i = 0; i < count; i++) {
      const r = 0.024 + random() * 0.028,
        z = (random() - 0.5) * 0.79,
        x = -0.045 + random() * 0.963;
      const mound = Math.max(0, 1 - ((x - 0.31) * 1.74) ** 2 - (z * 2.14) ** 2);
      const depth = 0.32 + 0.245 * mound - floor(x);
      const layer = random() ** 0.68;
      const height = r + depth * layer;
      // Exposed grains and those closest to the tail slip first.
      const resistance =
        (lip - x) * (0.94 - 0.48 * layer) * (0.84 + 0.32 * random());
      this.grains.push({
        r,
        z,
        x,
        height,
        resistance,
        phase: random() * 6.28,
        speed: 0.36 + random() * 0.6,
        lateral: (random() - 0.5) * 0.42,
        tint: new T.Color().setHSL(
          0.052 + random() * 0.035,
          0.39,
          0.038 + random() * 0.122,
        ),
      });
    }
    this.grains.sort((a, b) => a.resistance - b.resistance);
    this.grains.forEach((g, i) => this.mesh.setColorAt(i, g.tint));
    this.reset();
  }
  reset() {
    this.released = 0;
    this.time = 0;
    this.heights = new Float32Array(21 * 30);
    for (const g of this.grains) g.flight = null;
  }
  // A low spot near the projected impact becomes the resting place.
  // Accumulated soil raises the contact surface for subsequent grains.
  landing(x, z, r) {
    let best = Infinity,
      index,
      tx,
      tz;
    const ix = Math.round((x - 0.87) / 0.055),
      iz = Math.round(z / 0.055 + 14.5);
    for (let i = Math.max(0, ix - 7); i <= Math.min(20, ix + 7); i++)
      for (let j = Math.max(0, iz - 7); j <= Math.min(29, iz + 7); j++) {
        const k = i * 30 + j,
          cost =
            this.heights[k] +
            0.031 * Math.hypot(i - ix, j - iz) +
            0.012 * Math.max(0, 5 - i);
        if (cost < best) {
          best = cost;
          index = k;
          tx = 0.87 + i * 0.055;
          tz = (j - 14.5) * 0.055;
        }
      }
    const y = ground + this.heights[index] + r * 0.82;
    this.heights[index] += r * 1.18;
    return { x: tx, y, z: tz };
  }
  launch(g, angle) {
    const a = (angle * Math.PI) / 180,
      cos = Math.cos(a),
      sin = Math.sin(a);
    const y = floor(lip) + g.r + 0.014,
      dx = lip - 0.5,
      dy = y - 0.12;
    const x0 = 0.5 + dx * cos + dy * sin,
      y0 = 0.12 - dx * sin + dy * cos;
    const vx = g.speed * cos,
      vy = -g.speed * Math.sin(a - 0.25),
      gravity = 4.8;
    const hitTime = (h) =>
      (vy + Math.sqrt(vy * vy + 2 * gravity * Math.max(0.001, y0 - h))) /
      gravity;
    const t = hitTime(ground);
    const end = this.landing(x0 + vx * t, g.z + g.lateral * t, g.r);
    const duration = hitTime(end.y);
    g.flight = { start: this.time, x0, y0, vy, gravity, end, duration };
  }
  step(angle, load, dt) {
    this.time += dt;
    const n = Math.floor((1 - load) * count + 1e-8);
    while (this.released < n) this.launch(this.grains[this.released++], angle);
  }
  draw(angle, load) {
    const a = (angle * Math.PI) / 180,
      c = Math.cos(a),
      s = Math.sin(a),
      body = this.body;
    for (let i = 0; i < count; i++) {
      const g = this.grains[i],
        f = g.flight;
      let spin;
      if (!f) {
        const exit = (i + 1) / count;
        const t = clamp((1 - load) / exit, 0, 1);
        const slide = t * (0.56 + 0.44 * t);
        const x = g.x + (lip - g.x) * slide;
        const y =
          floor(x) +
          g.r +
          0.014 +
          (g.height - g.r) * Math.pow(1 - slide, 0.64) +
          0.012 * Math.sin(slide * 38 + g.phase) * Math.sin(Math.PI * slide);
        const z =
          g.z +
          0.019 * Math.sin(g.phase + slide * 21) * Math.sin(Math.PI * slide);
        body.position.set(
          0.5 + (x - 0.5) * c + (y - 0.12) * s,
          0.12 - (x - 0.5) * s + (y - 0.12) * c,
          z,
        );
        spin = (x - g.x) / g.r;
      } else {
        const age = this.time - f.start,
          dt = Math.min(age, f.duration),
          u = dt / f.duration;
        const bounce = clamp((age - f.duration) / 0.19, 0, 1);
        const y = f.y0 + f.vy * dt - 0.5 * f.gravity * dt * dt;
        body.position.set(
          f.x0 + (f.end.x - f.x0) * u,
          y + 0.027 * 4 * bounce * (1 - bounce),
          g.z + (f.end.z - g.z) * u,
        );
        spin = (lip - g.x) / g.r + dt * 10 + bounce * 1.45;
      }
      body.rotation.set(g.phase + spin * 0.42, g.phase * 3, g.phase - spin);
      body.scale.set(g.r, g.r * 0.87, g.r * 1.04);
      body.updateMatrix();
      this.mesh.setMatrixAt(i, body.matrix);
    }
    this.mesh.instanceMatrix.needsUpdate = true;
  }
}
