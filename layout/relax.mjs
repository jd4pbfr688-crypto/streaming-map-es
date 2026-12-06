// Poster-shaped spacing: pushes apart rectangles (half-width hw[i], half-height hh[i]) centred on (x[i], y[i])
// until none overlap, while a light pull keeps each one near where it started. A grid of cells as big as
// the largest rectangle means each one only checks its neighbours, so 40,000 titles take a few seconds.
// An overlapping pair moves apart along the axis that frees it sooner; the bigger one moves less.
// The page carries a copy of this function (relaxRects in site/index.html): keep the two the same.
export function relaxRects(x, y, hw, hh, { iters = 80, pull = 0.06, free = 12, tol = 0.03, mob = null } = {}) {
  const n = x.length, bx = Float64Array.from(x), by = Float64Array.from(y);
  let mw = 0, mh = 0;
  for (let i = 0; i < n; i++) { if (hw[i] > mw) mw = hw[i]; if (hh[i] > mh) mh = hh[i]; }
  const cw = 2 * mw || 1, ch = 2 * mh || 1, cell = new Map();
  const ord = Array.from({ length: n }, (_, i) => i), seen = new Int32Array(n);
  let moved = 0;
  for (let it = 0; it < iters; it++) {
    cell.clear();
    for (let i = 0; i < n; i++) {
      const k = Math.floor(x[i] / cw) * 65536 + Math.floor(y[i] / ch);
      const c = cell.get(k); if (c) c.push(i); else cell.set(k, [i]);
    }
    moved = 0;
    // sweep in one of four directions (left to right, top to bottom, and back), so a push travels across a
    // whole crowd in one round instead of one neighbour per round
    const d = it & 3, ax = d < 2 ? x : y, sg = d & 1 ? -1 : 1;
    ord.sort((a, b) => sg * (ax[a] - ax[b]));
    for (const i of ord) {
      const gx = Math.floor(x[i] / cw), gy = Math.floor(y[i] / ch);
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
        const c = cell.get((gx + a) * 65536 + gy + b); if (!c) continue;
        for (const j of c) {
          if (j === i || seen[j] === it + 1) continue;
          const dx = x[i] - x[j], dy = y[i] - y[j];
          const ox = hw[i] + hw[j] - Math.abs(dx); if (ox <= 0) continue;
          const oy = hh[i] + hh[j] - Math.abs(dy); if (oy <= 0) continue;
          // mob[i] (default 1): how freely a rectangle moves; a pinned one (low mob) leaves most of the move to the other
          const mi = mob ? mob[i] : 1, mj = mob ? mob[j] : 1, ai = hw[i] * hh[i] * mj, aj = hw[j] * hh[j] * mi;
          const wi = ai + aj > 0 ? aj / (ai + aj) : 0.5, wj = 1 - wi;
          if (ox / (hw[i] + hw[j]) < oy / (hh[i] + hh[j])) {
            const s = dx > 0 || (dx === 0 && i < j) ? 1 : -1;
            x[i] += s * ox * wi; x[j] -= s * ox * wj;
          } else {
            const s = dy > 0 || (dy === 0 && i < j) ? 1 : -1;
            y[i] += s * oy * wi; y[j] -= s * oy * wj;
          }
          if (ox > tol * hw[i] && oy > tol * hh[i]) moved++;
        }
      }
      seen[i] = it + 1;
    }
    if (it < iters - free) for (let i = 0; i < n; i++) { x[i] += (bx[i] - x[i]) * pull; y[i] += (by[i] - y[i]) * pull; }
    else if (!moved) break;
  }
  return moved;   // pairs still overlapping by more than the margin (tol) in the last round: 0 = none visible
}

