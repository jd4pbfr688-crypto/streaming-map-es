// Precompute the network: services on a ring, each film pulled towards the services it is on,
// so films on the same services gather in one blob (between those services when there are several).
// Usage: node layout.mjs input.json output.json
import { readFileSync, writeFileSync } from "node:fs";
import { forceSimulation, forceLink, forceManyBody, forceCollide } from "d3-force";
import { relaxRects } from "./relax.mjs";

const [, , inPath, outPath] = process.argv;
const D = JSON.parse(readFileSync(inPath, "utf8"));
const N = D.films.length;
const S = Math.max(1, Math.sqrt(N / 1300)); // grow the rings with the number of films
// Each film keeps a personal space of FILM_R (times its popularity size) so dots never overlap.
const FILM_R = 14;
// Zoomed in, the page draws a film as a poster (half width PW, half height PH, times its size) centred on the
// dot. After the simulation a last pass moves films apart until their posters (plus a small margin) are clear,
// or as nearly as a light pull towards where the simulation left them allows; the page shrinks what is left.

// Deterministic jitter so a rebuild gives the same picture.
const rand = (seed) => { let x = Math.sin(seed * 9301 + 49297) * 233280; return x - Math.floor(x); };

const hubs = [], byId = {};
const plats = D.platforms.filter((p) => p.n > 0); // ring order chosen by the build (smap/ring.py)
// Services get room round the ring in proportion to their size, so small services sit close together instead
// of each taking an equal slice and leaving the ring half empty. The build passes each service's share (w: its
// largest share of film area in any tier, so all tiers get the same angles: the page draws one set of
// services). Two neighbours are as far apart as their blobs need, plus a small gap for the logos.
const PR = 0.42 * FILM_R * 2, MARGIN = 1.06, PW = 0.865 * PR * MARGIN, PH = 1.3 * PR * MARGIN;
const PACK = D.pack || 0.75;   // how tightly posters pack in a blob: the full map needs looser, or posters must shrink
const area = (f) => (4 * PW * PH * (f.s || 1) ** 2) / PACK;
// a service's blob: the films only on it, and half of each shared film split between its services
const blob = plats.map((p) => Math.sqrt(D.films.reduce((a, f) => a + (f.p.length === 1 && f.p[0] === p.id ? area(f)
  : f.p.length > 1 && f.p.includes(p.id) ? area(f) / f.p.length / 2 : 0), 0) / Math.PI));
const bsum = blob.reduce((a, b) => a + b, 0) || 1;
const w = plats.map((p, i) => p.w ?? blob[i] / bsum), np = plats.length;
const arcs = plats.map((_, i) => (w[i] + w[(i + 1) % np]) / 2 + 0.25 / np);
const arcSum = arcs.reduce((a, b) => a + b, 0);
// The ring is just big enough for neighbouring blobs to sit side by side along their arc (RING_FIT < 1 lets
// them reach a little into the middle, where films on several services sit).
const RING_FIT = 0.7;
// The build gives the angles (smap/ring.py: services shared with the other country keep one angle in both).
let acc = 0;
const ang = plats.map((p, i) => { const a = D.angles?.[p.id] ?? -Math.PI / 2 + (2 * Math.PI * acc) / arcSum; acc += arcs[i]; return a; });
let RP = 0;
plats.forEach((_, i) => {
  const j = (i + 1) % np, step = ((ang[j] - ang[i]) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) || 2 * Math.PI;
  RP = Math.max(RP, (RING_FIT * (blob[i] + blob[j])) / step);
});
plats.forEach((p, i) => {
  const a = ang[i];
  const h = { type: "p", id: p.id, n: p.n, a, fx: RP * Math.cos(a), fy: RP * Math.sin(a) };
  hubs.push(h); byId["p:" + p.id] = h;
});

// Titles the other country shows on exactly the same services (D.anchor, at ring radius D.norm) are pinned
// where they are there, so switching country leaves them in place; the rest settle round them. (Posters are a
// little bigger or smaller here, so pinned ones may touch: the page shrinks them just enough.)
const ak = RP / (D.norm || 1), anchor = D.anchor || {};
let seeded = 0;
const fnodes = D.films.map((f) => {
  const an = anchor[String(f.id)], prev = an ? [an[0] * ak, an[1] * ak] : D.prev[String(f.id)];
  const hs = f.p.map((p) => byId["p:" + p]).filter(Boolean);
  let x, y;
  if (prev) { [x, y] = prev; seeded++; }
  else {
    x = hs.reduce((s, h) => s + h.fx, 0) / hs.length + (rand(f.id) - 0.5) * 80 * S;
    y = hs.reduce((s, h) => s + h.fy, 0) / hs.length + (rand(f.id + 0.5) - 0.5) * 80 * S;
  }
  return an ? { id: f.id, x, y, f, an: true, fx: x, fy: y } : { id: f.id, x, y, f };
});

const links = [];
for (const n of fnodes) {
  // popular films pull harder, so they take the middle of their blob and obscure ones settle at the edge
  for (const p of n.f.p) if (byId["p:" + p]) links.push({ source: n, target: byId["p:" + p], w: n.f.p.length, q: n.f.q ?? 0.5 });
}

const warm = seeded > fnodes.length * 0.5;
const sim = forceSimulation([...hubs, ...fnodes])
  .alpha(warm ? 0.25 : 1)
  .force("link", forceLink(links).distance(80 * S).strength((l) => (0.4 / l.w) * (0.3 + 1.4 * l.q)))
  .force("charge", forceManyBody().strength((n) => (n.type ? 0 : -4)).distanceMax(110 * Math.sqrt(S)).theta(1.2))
  // a poster is taller than wide: a circle its half height round it keeps posters stacked above one another apart
  .force("collide", forceCollide((n) => (n.type ? 60 * Math.sqrt(S) : PH * (n.f.s || 1))).iterations(3))
  .stop();
const ticks = warm ? 120 : 320;
for (let i = 0; i < ticks; i++) sim.tick();

const xs = Float64Array.from(fnodes, (n) => n.x), ys = Float64Array.from(fnodes, (n) => n.y);
const left = relaxRects(xs, ys, Float64Array.from(fnodes, (n) => PW * (n.f.s || 1)),
  Float64Array.from(fnodes, (n) => PH * (n.f.s || 1)), { iters: 150, pull: 0.02, free: 30, mob: Float64Array.from(fnodes, (n) => (n.an ? 0.02 : 1)) });
fnodes.forEach((n, i) => { n.x = xs[i]; n.y = ys[i]; });

const films = {};
for (const n of fnodes) films[n.id] = [Math.round(n.x), Math.round(n.y)];
writeFileSync(outPath, JSON.stringify({
  films,
  hubs: hubs.map((h) => ({ type: h.type, id: h.id, n: h.n, a: +h.a.toFixed(4), x: Math.round(h.fx), y: Math.round(h.fy) })),
  ring: Math.round(RP), spacing: FILM_R * 2,
}));
console.log(`layout: ring ${Math.round(RP)}, ${fnodes.length} films, ${hubs.length} hubs, ${ticks} ticks${warm ? " (seeded)" : ""}, ${left} poster pairs still overlapping`);
