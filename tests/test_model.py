import unittest

from smap.model import Rules, predict

OWNERS = {
    "regional_branch": r"\((japan|spain)\)",
    "groups": [
        {"key": "disney", "name": "Disney", "home": "disney", "studios": "walt disney|marvel studios", "wikidata": ["Q7414"]},
        {"key": "wbd", "name": "Warner Bros. Discovery", "home": "hbomax", "studios": "warner bros", "wikidata": []},
        {"key": "sony", "name": "Sony", "home": None, "studios": "columbia pictures", "wikidata": []},
        {"key": "netflix", "name": "Netflix", "home": "netflix", "studios": "netflix", "wikidata": []},
    ],
    "originals": ["netflix"],
    "commissioning_platforms": ["netflix", "prime", "appletv"],
}


def film(i, companies, platforms, year="2015"):
    return {"id": i, "companies": companies, "platforms": platforms, "year": year}


class OwnerTest(unittest.TestCase):
    def setUp(self):
        self.r = Rules(OWNERS, {"films": {"99": {"group": "indie", "note": "test"}}})

    def test_lead_studio(self):
        self.assertEqual(self.r.owner(film(1, ["Marvel Studios"], []), []), ("disney", "studio", "Marvel Studios", True))

    def test_co_producer_is_not_lead(self):
        g, src, _, lead = self.r.owner(film(2, ["Legendary", "Warner Bros. Pictures"], []), [])
        self.assertEqual((g, lead), ("wbd", False))

    def test_regional_branch_ignored(self):
        g, *_ = self.r.owner(film(3, ["Studio Ghibli", "The Walt Disney Company (Japan)"], []), [])
        self.assertEqual(g, "indie")

    def test_wikidata_fallback(self):
        self.assertEqual(self.r.owner(film(4, ["Some Co"], []), ["Q1", "Q7414"])[:2], ("disney", "wikidata"))

    def test_override(self):
        self.assertEqual(self.r.owner(film(99, ["Walt Disney Pictures"], []), [])[0], "indie")


class PredictTest(unittest.TestCase):
    def setUp(self):
        self.r = Rules(OWNERS, {"films": {}})

    def run_one(self, f, others=()):
        fs = [f, *others]
        for x in fs:
            x["group"], _, _, x["lead"] = self.r.owner(x, [])
        predict(fs, self.r, 2026)
        return f

    def test_home(self):
        f = self.run_one(film(1, ["Walt Disney Pictures"], ["disney", "netflix"]))
        self.assertEqual((f["status"], f["next"], f["conf"]), ("home", "disney", "high"))

    def test_licensed_returns_home(self):
        f = self.run_one(film(2, ["Warner Bros. Pictures"], ["netflix"]))
        self.assertEqual((f["status"], f["next"], f["conf"]), ("licensed", "hbomax", "medium"))

    def test_co_produced_is_low(self):
        f = self.run_one(film(3, ["Legendary", "Warner Bros. Pictures"], ["prime"]))
        self.assertEqual(f["conf"], "low")

    def test_original(self):
        self.assertEqual(self.run_one(film(4, ["Netflix"], ["netflix"]))["status"], "original")

    def test_recent_exclusive(self):
        f = self.run_one(film(5, ["Indie Co"], ["netflix"], year="2026"))
        self.assertEqual((f["status"], f["next"]), ("exclusive", "netflix"))

    def test_missing_year_is_not_recent(self):
        f = self.run_one(film(8, ["Indie Co"], ["netflix"], year=""))
        self.assertEqual((f["status"], f["next"]), ("indie", None))

    def test_old_indie_has_no_prediction(self):
        f = self.run_one(film(6, ["Indie Co"], ["filmin"], year="1990"))
        self.assertEqual((f["status"], f["next"]), ("indie", None))

    def test_group_without_service_uses_pattern(self):
        others = [film(10 + i, ["Columbia Pictures"], ["movistar"]) for i in range(3)]
        f = self.run_one(film(7, ["Columbia Pictures"], ["prime"]), others)
        self.assertEqual((f["status"], f["next"], f["conf"]), ("licensed", "movistar", "low"))


if __name__ == "__main__":
    unittest.main()
