"""python3 site/scripts/test_collect_stats.py"""

import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("collect_stats", Path(__file__).with_name("collect-stats.py"))
stats = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stats)


def release(tag, published, **assets):
    names = {"direct": "Familiar-Server.dmg", "versioned": f"Familiar-Server-{tag[1:]}.dmg", "model": "clap_text.onnx"}
    return {
        "tag_name": tag,
        "published_at": f"{published}T00:00:00Z",
        "assets": [{"name": names[k], "download_count": n} for k, n in assets.items()],
    }


class CollectStats(unittest.TestCase):
    def test_the_two_names_of_the_mac_download_are_counted_apart(self):
        [r] = stats.summarise_releases([release("v0.2.0-beta9", "2026-09-20", direct=2, versioned=5, model=3)])
        self.assertEqual((r["mac_direct"], r["mac_versioned"], r["model"]), (2, 5, 3))

    def test_releases_are_newest_first_and_those_without_a_mac_app_are_left_out(self):
        got = stats.summarise_releases([
            release("v0.1.0", "2026-01-01"),
            release("v0.2.0-beta9", "2026-09-20", versioned=1),
            release("v0.2.0-beta10", "2026-09-21", versioned=1),
        ])
        self.assertEqual([r["tag"] for r in got], ["v0.2.0-beta10", "v0.2.0-beta9"])

    def test_the_docker_total_is_read_exactly_not_as_the_rounded_label(self):
        html = '<span class="d-block">Total downloads</span>\n   <h3 title="8467">8.47K</h3>'
        self.assertEqual(stats.parse_docker_pulls(html), 8467)

    def test_a_changed_package_page_gives_none_rather_than_a_wrong_number(self):
        self.assertIsNone(stats.parse_docker_pulls("<h3>8.47K</h3>"))

    def test_a_second_run_on_one_day_replaces_it_and_keeps_the_others(self):
        history = {"days": [{"date": "2026-12-28", "stars": 1}, {"date": "2026-12-29", "stars": 2}]}
        got = stats.add_day(history, {"date": "2026-12-29", "stars": 3}, [])
        self.assertEqual([(d["date"], d["stars"]) for d in got["days"]], [("2026-12-28", 1), ("2026-12-29", 3)])


if __name__ == "__main__":
    unittest.main()
