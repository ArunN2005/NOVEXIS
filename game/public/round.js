export class Round {
  constructor(mode) {
    this.lined = mode === "novexis";
    this.angle = this.target = this.taps = this.score = this.elapsed = 0;
    this.load = 1;
  }
  tap() {
    if (!this.load) return;
    this.taps++;
    this.target = Math.min(46, this.target + 6.5);
  }
  step(dt) {
    if (!this.load) return 0;
    this.elapsed += dt;
    this.target = Math.max(0, this.target - dt * (7 + this.target * 0.84));
    this.angle += (this.target - this.angle) * (1 - Math.exp(-dt * 14));
    // The final layer clings more strongly to unlined steel.
    const threshold = this.lined
      ? 7 + 4 * (1 - this.load)
      : 15 + 11 * (1 - this.load);
    const rate = Math.max(0, this.angle - threshold) / (this.lined ? 225 : 272);
    const dumped = Math.min(this.load, rate * dt);
    this.load -= dumped;
    this.score = this.load
      ? Math.floor(10000 * (1 - this.load))
      : 10000 + Math.round(Math.max(0, 15 - this.elapsed) * 250);
    return dumped;
  }
}
