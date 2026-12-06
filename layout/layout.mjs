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
const RP = 1000 * S;
// Each film keeps a personal space of FILM_R (times its popularity size) so dots never overlap.
const FILM_R = 14;
// Zoomed in, the page draws a film as a poster (half width PW, half height PH, times its size) centred on the
// dot. After the simulation a last pass moves films apart until their posters (plus a small margin) are clear,
// or as nearly as a light pull towards where the simulation left them allows; the page shrinks what is left.
const PR = 0.42 * FILM_R * 2, MARGIN = 1.06, PW = 0.865 * PR * MARGIN, PH = 1.3 * PR * MARGIN;

// Deterministic jitter so a rebuild gives the same picture.
const rand = (seed) => { let x = Math.sin(seed * 9301 + 49297) * 233280; return x - Math.floor(x); };

const hubs = [], byId = {};
const plats = D.platforms.filter((p) => p.n > 0); // ring order chosen by the build (smap/ring.py)
plats.forEach((p, i) => {
  const a = -Math.PI / 2 + (i * 2 * Math.PI) / plats.length;
  const h = { type: "p", id: p.id, n: p.n, a, fx: RP * Math.cos(a), fy: RP * Math.sin(a) };
  hubs.push(h); byId["p:" + p.id] = h;
});

let seeded = 0;
const fnodes = D.films.map((f) => {
  const prev = D.prev[String(f.id)];
  const hs = f.p.map((p) => byId["p:" + p]).filter(Boolean);
  let x, y;
  if (prev) { [x, y] = prev; seeded++; }
  else {
    x = hs.reduce((s, h) => s + h.fx, 0) / hs.length + (rand(f.id) - 0.5) * 80 * S;
    y = hs.reduce((s, h) => s + h.fy, 0) / hs.length + (rand(f.id + 0.5) - 0.5) * 80 * S;
  }
  return { id: f.id, x, y, f };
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
  .force("collide", forceCollide((n) => (n.type ? 60 * Math.sqrt(S) : FILM_R * (n.f.s || 1))).iterations(2))
  .stop();
const ticks = warm ? 120 : 320;
for (let i = 0; i < ticks; i++) sim.tick();

const xs = Float64Array.from(fnodes, (n) => n.x), ys = Float64Array.from(fnodes, (n) => n.y);
const left = relaxRects(xs, ys, Float64Array.from(fnodes, (n) => PW * (n.f.s || 1)),
  Float64Array.from(fnodes, (n) => PH * (n.f.s || 1)), { iters: 150, pull: 0.02, free: 30 });
fnodes.forEach((n, i) => { n.x = xs[i]; n.y = ys[i]; });

const films = {};
for (const n of fnodes) films[n.id] = [Math.round(n.x), Math.round(n.y)];
writeFileSync(outPath, JSON.stringify({
  films,
  hubs: hubs.map((h) => ({ type: h.type, id: h.id, n: h.n, a: +h.a.toFixed(4), x: Math.round(h.fx), y: Math.round(h.fy) })),
  ring: Math.round(RP), spacing: FILM_R * 2,
}));
console.log(`layout: ${fnodes.length} films, ${hubs.length} hubs, ${ticks} ticks${warm ? " (seeded)" : ""}, ${left} poster pairs still overlapping`);
