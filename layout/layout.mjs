// Precompute the network: services on an outer ring, owner groups on an inner ring,
// independents in the centre, each film pulled towards the services it is on and its owner.
// Usage: node layout.mjs input.json output.json
import { readFileSync, writeFileSync } from "node:fs";
import { forceSimulation, forceLink, forceManyBody, forceCollide } from "d3-force";

const [, , inPath, outPath] = process.argv;
const D = JSON.parse(readFileSync(inPath, "utf8"));
const N = D.films.length;
const S = Math.max(1, Math.sqrt(N / 1300)); // grow the rings with the number of films
const RP = 1000 * S, RG = 540 * S;
// Each film keeps a personal space of FILM_R so the films fill the ring as a fabric of separate dots.
const FILM_R = 14;

// Deterministic jitter so a rebuild gives the same picture.
const rand = (seed) => { let x = Math.sin(seed * 9301 + 49297) * 233280; return x - Math.floor(x); };

const hubs = [], byId = {};
const plats = D.platforms.filter((p) => p.n > 0); // config order: stable from week to week
plats.forEach((p, i) => {
  const a = -Math.PI / 2 + (i * 2 * Math.PI) / plats.length;
  const h = { type: "p", id: p.id, n: p.n, a, fx: RP * Math.cos(a), fy: RP * Math.sin(a) };
  hubs.push(h); byId["p:" + p.id] = h;
});

const groupPlat = {};
for (const f of D.films) for (const p of f.p) {
  (groupPlat[f.g] ??= {})[p] = (groupPlat[f.g][p] || 0) + 1;
}
const used = {};
for (const g of [...D.groups].sort((a, b) => b.n - a.n)) {
  let x = 0, y = 0, a = 0;
  if (g.id !== "indie") {
    const hasHome = g.home && byId["p:" + g.home];
    const anchor = hasHome ? g.home : Object.entries(groupPlat[g.id]).sort((a, b) => b[1] - a[1])[0][0];
    const k = (used[anchor] = (used[anchor] || 0) + 1);
    a = byId["p:" + anchor].a + (k - 1) * 0.38 * (k % 2 ? 1 : -1);
    const r = (hasHome ? RG : RG * 0.72) * (k % 2 ? 1 : 0.78);
    x = r * Math.cos(a); y = r * Math.sin(a);
  }
  const h = { type: "g", id: g.id, n: g.n, a, fx: x, fy: y };
  hubs.push(h); byId["g:" + g.id] = h;
}

let seeded = 0;
const fnodes = D.films.map((f) => {
  const prev = D.prev[String(f.id)];
  const hs = [...f.p.map((p) => byId["p:" + p]), byId["g:" + f.g]].filter(Boolean);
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
  for (const p of n.f.p) if (byId["p:" + p]) links.push({ source: n, target: byId["p:" + p], kind: 0, w: n.f.p.length });
  links.push({ source: n, target: byId["g:" + n.f.g], kind: 2 });
}

const warm = seeded > fnodes.length * 0.5;
const sim = forceSimulation([...hubs, ...fnodes])
  .alpha(warm ? 0.25 : 1)
  .force("link", forceLink(links).distance((l) => (l.kind === 2 ? 300 * S : 80 * S)).strength((l) => (l.kind === 2 ? 0.04 : 0.4 / l.w)))
  .force("charge", forceManyBody().strength((n) => (n.type ? 0 : -4)).distanceMax(110 * Math.sqrt(S)).theta(1.2))
  .force("collide", forceCollide((n) => (n.type ? 60 * Math.sqrt(S) : FILM_R)).iterations(2))
  .stop();
const ticks = warm ? 120 : 320;
for (let i = 0; i < ticks; i++) sim.tick();

const films = {};
for (const n of fnodes) films[n.id] = [Math.round(n.x), Math.round(n.y)];
writeFileSync(outPath, JSON.stringify({
  films,
  hubs: hubs.map((h) => ({ type: h.type, id: h.id, n: h.n, a: +h.a.toFixed(4), x: Math.round(h.fx), y: Math.round(h.fy) })),
  ring: Math.round(RP), spacing: FILM_R * 2,
}));
console.log(`layout: ${fnodes.length} films, ${hubs.length} hubs, ${ticks} ticks${warm ? " (seeded)" : ""}`);
