import fs from "node:fs";
import { MeshoptSimplifier as s } from "meshoptimizer";
await s.ready;
const b = fs.readFileSync(fs.readdirSync(".").find((x) => x.endsWith(".glb"))),
  end = 20 + b.readUInt32LE(12),
  j = JSON.parse(b.toString("utf8", 20, end));
function data(i, k = 1) {
  let a = j.accessors[i];
  return new (i >= 3 ? Uint32Array : Float32Array)(
    b.buffer,
    b.byteOffset +
      end +
      8 +
      j.bufferViews[a.bufferView].byteOffset +
      (a.byteOffset || 0),
    a.count * k,
  );
}
for (const [i, img] of j.images.entries()) {
  const v = j.bufferViews[img.bufferView],
    start = end + 8 + v.byteOffset;
  fs.writeFileSync(
    "public/map" + i + ".jpg",
    b.subarray(start, start + v.byteLength),
  );
}
for (let i of [4, 3]) {
  let idx = data(i).slice(),
    [map, n] = s.compactMesh(idx),
    pos = new Float32Array(n * 3),
    attrs = new Float32Array(n * 5);
  function copy(src, dst, a, d, k) {
    for (let x = 0; x < map.length; x++)
      if (map[x] < n)
        for (let y = 0; y < a; y++) dst[d * map[x] + y + k] = src[a * x + y];
  }
  copy(data(0, 3), pos, 3, 3, 0);
  copy(data(1, 2), attrs, 2, 5, 0);
  copy(data(2, 3), attrs, 3, 5, 2);
  let [out, err] = s.simplifyWithAttributes(
    idx,
    pos,
    3,
    attrs,
    5,
    [0.25, 0.25, 0.003, 0.003, 0.003],
    null,
    i == 3 ? 1545000 : 375000,
    0.01,
    ["Permissive", "Prune"],
  );
  console.log(out.length, err);
  [map, n] = s.compactMesh(out);
  let v = new Float32Array(n * 8);
  copy(pos, v, 3, 8, 0);
  copy(attrs, v, 5, 8, 3);
  fs.writeFileSync(
    "public/detail" + i + ".bin",
    Buffer.concat([
      Buffer.from(new Uint32Array([n]).buffer),
      Buffer.from(v.buffer),
      Buffer.from(out.buffer),
    ]),
  );
}
