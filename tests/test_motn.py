import unittest
from unittest import mock

from smap import motn
from smap.config import TV_OFFSET


class MotnTest(unittest.TestCase):
    def test_ids_follow_our_id_space(self):
        self.assertEqual(motn._id({"tmdbId": "movie/111"}), 111)
        self.assertEqual(motn._id({"tmdbId": "tv/1399"}), TV_OFFSET + 1399)
        self.assertIsNone(motn._id({}))

    def test_quota_left_from_either_host(self):
        self.assertEqual(motn._remaining({"X-Quota-Granted": "1000", "X-Quota-Used": "151"}), 849)
        self.assertEqual(motn._remaining({"X-RateLimit-Requests-Remaining": "12"}), 12)
        self.assertIsNone(motn._remaining({}))

    def test_netflix_list_replaces_tmdb_netflix(self):
        by_film = {1: {"netflix"}, 2: {"netflix", "hbomax"}, 3: {"hbomax"}}
        with mock.patch.object(motn, "ready", return_value={2, 3, 4}):
            self.assertTrue(motn.apply(by_film, log=lambda *a: None))
        self.assertEqual(by_film, {2: {"netflix", "hbomax"}, 3: {"hbomax", "netflix"}, 4: {"netflix"}})

    def test_not_used_until_listed(self):
        by_film = {1: {"netflix"}}
        with mock.patch.object(motn, "ready", return_value=None):
            self.assertFalse(motn.apply(by_film, log=lambda *a: None))
        self.assertEqual(by_film, {1: {"netflix"}})
