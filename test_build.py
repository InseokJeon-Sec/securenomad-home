"""python3 -m unittest  인터넷 없이 고르는 규칙과 화면 출력을 확인한다."""
import contextlib
import io
import json
import unittest
from datetime import date
from unittest import mock

import build
import collect as c

T = date(2026, 12, 17)
COLS = ["id", "vendor", "product", "type", "epss", "pri", "due", "seen"]


def dash(queue, fresh=()):
    return {"generatedAt": "2026-12-17T02:04:18Z", "cols": COLS, "queue": queue, "fresh": list(fresh)}


def row(n, due, name="제품", epss=0.1):
    return [f"CVE-2026-{n}", "벤더", name, "유형", epss, 1, due, "2026-12-17"]


def feed(*posts):
    items = "".join(f"<item><title><![CDATA[{t}]]></title><link>{l}</link><pubDate>{d}</pubDate><description><![CDATA[{x}]]></description></item>" for t, l, d, x in posts)
    return f"<rss><channel>{items}</channel></rss>".encode()


class Pick(unittest.TestCase):
    def test_due_order(self):
        q = [row(1001, "2026-12-19", "나중"), row(1002, "2026-12-16", "지남"), row(1003, "2026-12-18", "먼저"),
             row(1004, "2026-12-19", "리포트", 0), row(1005, "2026-12-19", "높음", 0.9)]
        rep = [{"id": "2026-12-17", "date": "2026-12-17", "title": "제목"}]
        out = c.pick_patch(dash(q), rep, {"items": [{"name": "이름", "cves": ["CVE-2026-1004"], "line": "설명"}]}, T)
        self.assertEqual([i["name"] for i in out["items"]], ["벤더 먼저", "이름", "벤더 높음", "벤더 나중"])
        self.assertEqual(len(out["dues"]), 4)

    def test_report_expires(self):
        rep = [{"id": "2026-12-09", "date": "2026-12-09", "title": "지난 리포트"}]
        self.assertIsNone(c.pick_patch(dash([]), rep, {"items": []}, T)["report"])

    def test_week_then_month(self):
        f = [row(1, "", "a")[:7] + ["2026-12-14"], row(2, "", "b")[:7] + ["2026-12-13"]]
        self.assertEqual(c.pick_patch(dash([], f), [], None, T)["fresh"], {"period": "week", "n": 1})
        self.assertEqual(c.pick_patch(dash([], f), [], None, date(2026, 12, 21))["fresh"], {"period": "month", "n": 2})

    def test_news(self):
        news = c.parse_feed(feed(
            ("주간 보안 브리핑 2026-W50 (12월 7일 ~ 12월 13일)", c.NEWS + "a", "Mon, 14 Dec 2026 00:00:00 GMT", "하나, 둘, 셋과 넷 등 12월 둘째 주 보안 이슈 정리"),
            ("바깥 글", "https://example.com/x", "Mon, 14 Dec 2026 00:00:00 GMT", "")))
        notes = c.parse_feed(feed(("제목 — 부제", c.NEWS + "notes/b", "Wed, 16 Dec 2026 00:00:00 GMT", "")))
        out = c.pick_news(news, notes)
        self.assertEqual(out["brief"]["headline"], "하나, 둘")
        self.assertEqual([(p["name"], p["sub"]) for p in out["posts"]], [("제목", "부제")])

    def test_failure_keeps_old(self):
        # 일부러 낸 실패가 실행 기록에 경고로 남지 않게 출력을 가린다
        with mock.patch.object(c, "fetch", side_effect=OSError("끊김")), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(c.collect(), json.loads((c.ROOT / "data/snapshot.json").read_text("utf-8")))


class Board(unittest.TestCase):
    def test_daily(self):   # 오래된 날 → 오늘 순서의 14칸
        d = c.daily(["2026-12-17", "2026-12-17", "2026-12-11", "2026-12-03"], T)
        self.assertEqual((len(d), d[-1], d[7], sum(d)), (14, 2, 1, 3))

    def test_tile(self):   # 최근 7일 합계와 지난 7일 대비 증감
        html = build.tile("https://x/", "라벨", "건", {"last7": 0, "daily": [1] * 7 + [0, 0, 0, 0, 0, 2, 3]})
        self.assertIn("<b>5<small>건</small></b>", html)
        self.assertIn("지난 7일보다 ▼2", html)
        self.assertIn('class="spark"', html)
        self.assertNotIn("spark", build.tile("https://x/", "라벨", "건", {"last7": 4}))


class Search(unittest.TestCase):
    def test_lists(self):   # 사이트마다 목록을 모으고 g에 사이트 이름을 붙인다. 한 곳이 실패해도 나머지는 남는다
        def fake(url, tries=3):
            if "wiki" in url or url == c.LIVE_SEARCH:
                raise OSError("끊김")
            if "reports/index.json" in url:
                return json.dumps({"reports": [{"id": "2026-12-24", "date": "2026-12-24", "title": "리포트"}]}).encode()
            return json.dumps([{"t": "제목", "u": "https://x.securenomad.kr/a"}, {"t": "", "u": "https://x"}, {"t": "나쁜 주소", "u": "javascript:alert(1)"}]).encode()
        with mock.patch.object(c, "fetch", side_effect=fake), contextlib.redirect_stderr(io.StringIO()):
            out = c.search_lists()
        self.assertEqual(sorted({x["g"] for x in out}), ["Control", "News", "Patch First"])
        self.assertFalse(any(x["u"].startswith("javascript") for x in out))


class YouTube(unittest.TestCase):
    def test_feed(self):
        raw = (b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">'
               b'<entry><yt:videoId>abcdefghijk</yt:videoId><title>EP1</title><published>2026-12-20T09:00:00+00:00</published></entry></feed>')
        self.assertEqual(c.parse_yt_feed(raw), [{"id": "abcdefghijk", "title": "EP1", "date": "2026-12-20"}])

    def test_page(self):   # 피드가 막혔을 때 채널 화면에서 읽는다. '2일 전'은 이틀 전 날짜로
        item = {"richItemRenderer": {"content": {"lockupViewModel": {"contentId": "abcdefghijk", "metadata": {"lockupMetadataViewModel": {
            "title": {"content": "EP2"}, "metadata": {"rows": [{"text": {"content": "2일 전"}}]}}}}}}}
        data = {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"selected": True, "content": {"richGridRenderer": {"contents": [item]}}}}]}}}
        html = f"<script>var ytInitialData = {json.dumps(data, ensure_ascii=False)};</script>"
        self.assertEqual(c.parse_yt_page(html, T), [{"id": "abcdefghijk", "title": "EP2", "date": "2026-12-15"}])


class Page(unittest.TestCase):
    def setUp(self):
        self.conf = json.loads((build.ROOT / "sites.json").read_text("utf-8"))
        self.data = json.loads((build.ROOT / "data/snapshot.json").read_text("utf-8"))

    def test_incidents(self):
        idx = {"total": 4, "kr": 3, "global": 1, "items": [
            {"title": f"사고 {n}", "url": f"{c.NEWS}incidents/inc-2026-00{n}", "type": "정보 유출", "sector": "금융",
             "scale": "대", "disclosed": f"2026-12-0{n}"} for n in (4, 3, 2, 1)]}
        out = c.pick_incidents(idx)
        self.assertEqual(len(out["recent"]), 3)
        self.assertEqual(out["recent"][0]["sub"], "정보 유출 · 금융 · 규모 대")
        data = json.loads(json.dumps(self.data))
        data["news"]["incidents"] = out
        self.assertIn("사고 사례 4건", build.page(self.conf, data, T))
        data["news"]["incidents"] = None   # 못 읽으면 칸이 사라질 뿐 카드는 그대로
        self.assertNotIn("최근 보안 사고", build.page(self.conf, data, T))

    def test_escapes(self):
        self.data["news"]["posts"][0]["name"] = "<script>alert(1)</script>"
        html = build.page(self.conf, self.data, T)
        self.assertNotIn("<script>alert", html)

    def test_new_site(self):
        self.conf["sites"].append({"id": "new", "name": "새 사이트", "url": "https://new.securenomad.kr/", "desc": "설명"})
        html = build.page(self.conf, self.data, T)
        self.assertEqual(html.count('class="stop"'), len(self.conf["sites"]))
        self.assertEqual(html.count('class="stop me"'), 1 + len(self.conf["links"]))
        nav = html[html.index('<nav class="map"'):html.index("</nav>")]   # 지도 안의 바깥 링크만 센다
        self.assertEqual(nav.count('target="_blank"'), len(self.conf["links"]))
        self.assertIn('<a class="cap" href="https://new.securenomad.kr/">', html)

    def test_private(self):   # 길 끝과 하단에 한 번씩, 검색엔진이 따라가지 않게
        html = build.page(self.conf, self.data, T)
        self.assertEqual(html.count(self.conf["private"]["url"]), 2)
        self.assertEqual(html.count('rel="nofollow noreferrer"'), 2)

    def test_about(self):   # 두 언어의 항목 수가 같고, 서로를 가리킨다
        p = json.loads((build.ROOT / "profile.json").read_text("utf-8"))
        shape = lambda x: [(set(s) - {"title"}, [len(v) for k, v in s.items() if k not in ("title", "contact")]) for s in x["sections"]]
        self.assertEqual(shape(p["ko"]), shape(p["en"]))
        self.assertIn('href="en/about"', build.about(self.conf, p["ko"], "ko"))
        en = build.about(self.conf, p["en"], "en")
        self.assertIn('href="../about"', en)
        self.assertIn('href="../site.css"', en)

    def test_new_marks(self):   # 하루 안에 새 소식이 있는 거점에만 점이 찍힌다
        self.assertEqual(build.fresh(self.data, date(2026, 12, 25)), {"youtube"})
        html = build.page(self.conf, self.data, date(2026, 12, 25))
        self.assertEqual(html.count('class="pip"'), 1)
        self.assertEqual(build.fresh(self.data, date(2027, 1, 30)), set())

    def test_week_and_youtube(self):
        html = build.page(self.conf, self.data, T)
        self.assertIn('<section class="board"', html)
        self.assertIn("YouTube 새 영상", html)
        self.assertEqual(html.count("youtube.com/watch?v="), 3)
        self.assertIn('class="owner"', html)
        self.assertIn('class="theme"', html)
        data = json.loads(json.dumps(self.data))
        data["youtube"] = None   # 영상을 못 읽으면 카드와 칸만 빠진다
        html = build.page(self.conf, data, T)
        self.assertNotIn('class="card yt"', html)
        self.assertNotIn("YouTube 새 영상", html)

    def test_year_later(self):   # 오래된 값만 남아도 페이지는 만들어진다
        self.assertIn("기한이 남은 항목이 없습니다.", build.page(self.conf, self.data, date(2027, 12, 17)))


if __name__ == "__main__":
    unittest.main()
