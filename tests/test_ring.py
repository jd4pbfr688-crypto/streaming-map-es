import unittest

from smap import ring


def films(pairs):
    return [{"platforms": list(p)} for p in pairs]


class RingTest(unittest.TestCase):
    def test_services_sharing_films_end_up_adjacent(self):
        keys = ["a", "b", "c", "d", "e", "f"]
        fs = films([("a", "d")] * 50 + [("b", "e")] * 40 + [("c", "f")] * 30)
        o = ring.choose(keys, fs)
        n = len(o)
        for x, y in (("a", "d"), ("b", "e"), ("c", "f")):
            d = abs(o.index(x) - o.index(y))
            self.assertEqual(min(d, n - d), 1, o)

    def test_keeps_previous_order_when_nearly_as_good(self):
        keys = ["a", "b", "c", "d"]
        fs = films([("a", "b")] * 10 + [("c", "d")] * 10 + [("a", "c")] * 1)
        prev = ["a", "b", "d", "c"]
        self.assertEqual(ring.choose(keys, fs, prev), prev)

    def test_deterministic(self):
        keys = list("abcdefg")
        fs = films([("a", "g"), ("b", "f"), ("c", "e")] * 5)
        self.assertEqual(ring.choose(keys, fs), ring.choose(keys, fs))


if __name__ == "__main__":
    unittest.main()
