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
