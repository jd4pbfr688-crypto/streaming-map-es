"""Order the services around the ring so that services sharing many films sit side by side.

A film on several services is placed between them, so the distance around the ring between
two services decides how far their shared films are stretched. The cost of an order is the
sum, over every pair of services, of (films on both) x (steps apart around the ring).
"""
from itertools import combinations


def shared(films, keys):
    w = {a: {b: 0 for b in keys} for a in keys}
    for f in films:
        ps = [p for p in f["platforms"] if p in w]
        for a, b in combinations(ps, 2):
            w[a][b] += 1
            w[b][a] += 1
    return w


def cost(order, w):
    n, pos = len(order), {k: i for i, k in enumerate(order)}
    total = 0
    for a, b in combinations(order, 2):
        d = abs(pos[a] - pos[b])
        total += w[a][b] * min(d, n - d)
    return total


def best_order(keys, w):
    """Deterministic local search (swaps and segment reversals) from a few starting orders."""
    keys = list(keys)
    if len(keys) < 4:
        return keys
    starts = [keys]
    # greedy chain: start from the most-shared service, always add the one sharing most with the chain's end
    first = max(keys, key=lambda k: sum(w[k].values()))
    chain, rest = [first], set(keys) - {first}
    while rest:
        nxt = max(sorted(rest), key=lambda k: w[chain[-1]][k])
        chain.append(nxt)
        rest.remove(nxt)
    starts.append(chain)
    best, best_c = None, None
    for start in starts:
        o, c = list(start), cost(start, w)
        improved = True
        while improved:
            improved = False
            for i in range(len(o)):
                for j in range(i + 1, len(o)):
                    for cand in (o[:i] + [o[j]] + o[i + 1:j] + [o[i]] + o[j + 1:], o[:i] + o[i:j + 1][::-1] + o[j + 1:]):
                        cc = cost(cand, w)
                        if cc < c:
                            o, c, improved = cand, cc, True
        if best_c is None or c < best_c:
            best, best_c = o, c
    # same ring whichever way round or wherever it starts: start from the first configured key, clockwise
    i = best.index(keys[0])
    best = best[i:] + best[:i]
    rev = [best[0]] + best[1:][::-1]
    return min(best, rev, key=lambda o: [keys.index(k) for k in o])


def choose(keys, films, previous=None, keep_within=0.9):
    """Best order, unless last week's order is nearly as good: then keep it so the picture stays put."""
    w = shared(films, keys)
    new = best_order(keys, w)
    if previous and sorted(previous) == sorted(keys) and cost(new, w) > keep_within * cost(previous, w):
        return list(previous)
    return new


# ---------- one ring for both countries ----------
# Services found in both countries (Netflix, Prime Video...) sit at the same angle in each, so switching
# country does not move them. Each country's build records its order and each service's share of room (w)
# in data/ring-plan.json; the angles come from every country there whose order keeps the shared services
# in the same round order as Spain's (the reference). Between two neighbouring shared services the gap is as
# wide as the country that needs most room there, and each country spreads its own services through it.
GAP = 0.02  # room between two services besides their blobs (share of a full turn, before scaling)


def _rot(seq, ref):
    """seq is ref turned round to start elsewhere (same round order, same direction)."""
    if len(seq) != len(ref) or not seq:
        return len(seq) == len(ref)
    i = ref.index(seq[0]) if seq[0] in ref else -1
    return i >= 0 and ref[i:] + ref[:i] == seq


def compatible(order, ref):
    common = set(order) & set(ref)
    return _rot([k for k in order if k in common], [k for k in ref if k in common])


def choose_with(keys, films, previous, ref, empty_of=None):
    """choose(), keeping the services shared with ref in ref's round order (a country following Spain).
    empty_of(order), if given, is the share of the ring that order would leave empty: it counts against it, so
    this country's big services settle where the other country's big services already need room."""
    w = shared(films, keys)
    common = [k for k in ref if k in keys]
    if len(common) < 3:
        return choose(keys, films, previous)
    pen = lambda o: (cost(o, w) * (1 + 3 * empty_of(o)) if empty_of else cost(o, w)) + (0 if compatible(o, ref) else 10 ** 12)
    # start: the shared services in ref's order, each other service put where it costs least
    o = list(common)
    for k in sorted(set(keys) - set(common), key=lambda k: -sum(w[k].values())):
        o = min((o[:i] + [k] + o[i:] for i in range(1, len(o) + 1)), key=lambda c: cost(c, w))
    c = pen(o)
    improved = True
    while improved:
        improved = False
        for i in range(len(o)):
            for j in range(i + 1, len(o)):
                for cand in (o[:i] + [o[j]] + o[i + 1:j] + [o[i]] + o[j + 1:], o[:i] + o[i:j + 1][::-1] + o[j + 1:]):
                    cc = pen(cand)
                    if cc < c:
                        o, c, improved = cand, cc, True
    i = o.index(keys[0])
    o = o[i:] + o[:i]
    if previous and sorted(previous) == sorted(keys) and compatible(previous, ref) and c > 0.9 * pen(previous):
        return list(previous)
    return o


def _arcs(order, w):
    return [(w[order[i]] + w[order[(i + 1) % len(order)]]) / 2 + GAP for i in range(len(order))]


def _gaps(plan, country, ref_country="es"):
    """None if no other country shares the ring. Else the shared services in round order; per country, for each
    gap between two neighbouring shared services, the services inside it and the arcs along the way; and G,
    each gap's width (the most any country needs there)."""
    me = plan[country]
    ref = plan.get(ref_country, me)["order"]
    peers = {c: p for c, p in plan.items() if compatible(p["order"], ref)}
    if country not in peers:
        peers = {country: me}
    common = [k for k in ref if all(k in p["order"] for p in peers.values())]
    if len(peers) < 2 or len(common) < 2:
        return None

    def legs(p):
        o, arcs = p["order"], _arcs(p["order"], p["w"])
        out = []
        for g, s in enumerate(common):
            e, i = common[(g + 1) % len(common)], o.index(s)
            inside, run, j = [], [arcs[i]], (i + 1) % len(o)
            while o[j] != e:
                inside.append(o[j])
                run.append(arcs[j])
                j = (j + 1) % len(o)
            out.append((inside, run))
        return out

    L = {c: legs(p) for c, p in peers.items()}
    return common, L, [max(sum(L[c][g][1]) for c in L) for g in range(len(common))]


def empty(plan, country, ref_country="es"):
    """Share of the ring left empty, on average over the countries: room one country needs in a gap and another
    does not."""
    got = _gaps(plan, country, ref_country)
    if not got:
        return 0.0
    _, L, G = got
    return sum(sum(G) - sum(sum(run) for _, run in L[c]) for c in L) / len(L) / sum(G)


def angles(plan, country, ref_country="es"):
    """{service: angle} for country, from every compatible country in plan ({country: {order, w}})."""
    import math
    me, got = plan[country], _gaps(plan, country, ref_country)
    out, acc = {}, 0.0
    if not got:  # nothing to share: the country's own spacing, first service at the top
        arcs = _arcs(me["order"], me["w"])
        for k, arc in zip(me["order"], arcs):
            out[k] = -math.pi / 2 + 2 * math.pi * acc / sum(arcs)
            acc += arc
        return out
    common, L, G = got
    for g, s in enumerate(common):
        base = -math.pi / 2 + 2 * math.pi * acc / sum(G)
        out[s] = base
        inside, run = L[country][g]
        span, a = 2 * math.pi * G[g] / sum(G), 0.0
        for k, arc in zip(inside, run):
            a += arc
            out[k] = base + span * a / sum(run)
        acc += G[g]
    return out
