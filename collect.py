"""Patch First, News, YouTube에서 대문에 보여 줄 내용만 추린다. 표준 라이브러리만 쓴다.

한쪽을 읽지 못하면 지금 공개된 대문의 값, 그다음 data/snapshot.json의 값을 쓴다.
"""
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).parent
PATCH = "https://patch.securenomad.kr/"
NEWS = "https://news.securenomad.kr/"   # 2026-12 위키에서 분리
CONTROL = "https://control.securenomad.kr/"
WIKI = "https://wiki.securenomad.kr/"
LIVE_SEARCH = "https://securenomad.kr/search.json"
LIVE = "https://securenomad.kr/data.json"
YT_CHANNEL = "UCuBIK5huA6o4rhDIuo9Dabw"   # @SecureNomad
YT_FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={YT_CHANNEL}"
YT_PAGE = "https://www.youtube.com/@SecureNomad/videos"   # 피드가 막힐 때 쓰는 두 번째 길
KST = timezone(timedelta(hours=9))
CVE = re.compile(r"CVE-\d{4}-\d{4,}")


def fetch(url, tries=3):
    req = urllib.request.Request(url, headers={"User-Agent": "securenomad-home", "Accept-Language": "ko-KR,ko;q=0.9"})
    for n in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except OSError:
            if n == tries - 1:
                raise


def since7(today):
    """최근 7일(오늘 포함)의 첫날."""
    return str(today - timedelta(days=6))


def daily(dates, today, n=14):
    """최근 n일의 날짜별 건수(오래된 날 → 오늘). 상황판 막대와 지난 7일 대비 증감에 쓴다."""
    days = [str(today - timedelta(days=n - 1 - i)) for i in range(n)]
    return [sum(str(d)[:10] == day for d in dates) for day in days]


def text(s, limit=160):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


def target(vendor, product):
    """벤더와 제품 이름이 겹치면 한 번만 쓴다."""
    product = (product or "").replace("Multiple Products", "여러 제품").replace("Multiple ", "여러 ")
    if not vendor or not product:
        return product or vendor or ""
    return product if product.lower().split()[0] == vendor.lower().split()[0] else f"{vendor} {product}"


def pick_patch(dash, reports, report, today):
    cols = {c: i for i, c in enumerate(dash["cols"])}
    get = lambda r, c: r[cols[c]]
    monday = str(today - timedelta(days=today.weekday()))
    month = f"{today:%Y-%m}-01"
    now1 = [get(r, "seen") for r in dash["fresh"] if get(r, "pri") == 1]
    week = sum(s >= monday for s in now1)
    fresh = {"period": "week", "n": week} if week else {"period": "month", "n": sum(s >= month for s in now1)}
    last7 = sum(s >= since7(today) for s in now1)

    recent = reports and (today - date.fromisoformat(reports[0]["date"])).days <= 7
    info = {}   # CVE -> (리포트에서 다룬 순서, 이름, 한 줄 설명)
    if recent and report:
        for i, it in enumerate(report["items"]):
            for c in it["cves"]:
                info[c] = (i, it["name"], it["line"])

    queue = sorted((r for r in dash["queue"] if get(r, "due") >= str(today)), key=lambda r: (
        get(r, "due"), info.get(get(r, "id"), (99,))[0], -(get(r, "epss") or 0), get(r, "id")))
    items, names = [], set()
    for r in queue:
        cid = get(r, "id")
        if not CVE.fullmatch(cid):
            continue
        _, name, line = info.get(cid, (99, target(get(r, "vendor"), get(r, "product")), get(r, "type")))
        if name in names:   # 같은 제품은 한 줄만
            continue
        names.add(name)
        items.append({"id": cid, "name": text(name, 60), "line": text(line, 80), "due": get(r, "due")})
    return {
        "asOf": dash["generatedAt"], "fresh": fresh, "last7": last7, "daily": daily(now1, today),
        "dues": [get(r, "due") for r in queue],
        "items": items[:30],     # 날짜가 지나면 화면에서 빠지므로 넉넉히 둔다
        "report": {"id": reports[0]["id"], "date": reports[0]["date"], "title": text(reports[0]["title"])} if recent else None,
    }


def patch(today):
    get = lambda p: json.loads(fetch(f"{PATCH}data/{p}"))
    reports = get("reports/index.json")["reports"]
    report = get(f"reports/{reports[0]['id']}.json") if reports else None
    return pick_patch(get("dash.json"), reports, report, today)


def parse_feed(raw):
    out = []
    for i in ET.fromstring(raw).iter("item"):
        link = (i.findtext("link") or "").strip()
        if link.startswith(NEWS):
            out.append({"title": text(i.findtext("title")), "link": link,
                        "date": str(parsedate_to_datetime(i.findtext("pubDate")).date()),
                        "desc": text(i.findtext("description"), 400)})
    return out


def headline(desc):
    """주간 브리핑 설명에서 앞의 두 소식만 제목으로 쓴다."""
    desc = re.sub(r"\s*등 \d+월 \S+ 주 보안 이슈 정리$", "", desc)
    parts = desc.split(", ")
    two = ", ".join(parts[:2])
    return two if len(two) <= 80 else text(parts[0], 80)


def split_title(t):
    m = re.fullmatch(r"(주간 보안 브리핑 \S+) \((.+)\)", t)
    if m:
        return m.group(1), m.group(2)
    a, _, b = t.partition(" — ")
    return a, b


def pick_news(news, notes, today=None):
    brief = next((p for p in news if p["title"].startswith("주간 보안 브리핑")), None)
    posts = sorted((p for p in notes + news if p is not brief), key=lambda p: p["date"], reverse=True)[:5]
    today = today or datetime.now(KST).date()
    out = {"brief": None, "posts": [], "last7": sum(p["date"] >= since7(today) for p in notes + news),
           "daily": daily([p["date"] for p in notes + news], today)}
    if brief:
        name, span = split_title(brief["title"])
        out["brief"] = {"headline": headline(brief["desc"]), "name": name, "span": span, "link": brief["link"]}
    for p in posts:
        a, b = split_title(p["title"])
        out["posts"].append({"date": p["date"], "name": a, "sub": b, "link": p["link"]})
    if not out["posts"]:
        raise ValueError("News 글이 없습니다")
    return out


def pick_incidents(index, n=3, today=None):
    """News의 보안 사고 아카이브(/incidents/index.json)에서 최근 n건과 건수만 추린다."""
    today = today or datetime.now(KST).date()
    items = [i for i in index["items"] if i.get("url", "").startswith(NEWS)]
    return {
        "total": index["total"], "kr": index["kr"], "global": index["global"],
        "last7": sum((i.get("disclosed") or "") >= since7(today) for i in items),   # 최근 7일 안에 공개된 사고
        "daily": daily([i.get("disclosed") or "" for i in items], today),
        "recent": [{"title": text(i["title"], 70), "link": i["url"], "date": i["disclosed"],
                    "sub": " · ".join(x for x in (i["type"], i["sector"], f'규모 {i["scale"]}') if x)}
                   for i in items[:n]],
    }


def news(today):
    out = pick_news(parse_feed(fetch(f"{NEWS}rss.xml")), parse_feed(fetch(f"{NEWS}notes/rss.xml")), today)
    try:   # 사고 아카이브를 못 읽어도 News 카드는 그대로 보여 준다
        out["incidents"] = pick_incidents(json.loads(fetch(f"{NEWS}incidents/index.json")), today=today)
    except (OSError, ValueError, KeyError) as err:
        print(f"사고 아카이브를 읽지 못함: {err}", file=sys.stderr)
        out["incidents"] = None
    return out


AGO = re.compile(r"(\d+)\s*(초|분|시간|일|주|개월|년|second|minute|hour|day|week|month|year)")
DAYS = {"초": 0, "분": 0, "시간": 0, "일": 1, "주": 7, "개월": 30, "년": 365,
        "second": 0, "minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}


def parse_yt_feed(raw):
    """YouTube 채널 Atom 피드. 새 영상이 앞에 온다."""
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    return [{"id": x.findtext("yt:videoId", namespaces=ns), "title": text(x.findtext("a:title", namespaces=ns), 120),
             "date": (x.findtext("a:published", namespaces=ns) or "")[:10]}
            for x in ET.fromstring(raw).findall("a:entry", ns)]


def parse_yt_page(html, today):
    """채널 동영상 탭의 첫 화면 자료(ytInitialData). 올린 날은 '1일 전' 같은 표시로 어림한다."""
    i = html.index("var ytInitialData = ") + 20
    data = json.loads(html[i:html.index(";</script>", i)])
    tab = next(t["tabRenderer"] for t in data["contents"]["twoColumnBrowseResultsRenderer"]["tabs"]
               if t.get("tabRenderer", {}).get("selected"))
    out = []
    for item in tab["content"]["richGridRenderer"]["contents"]:
        c = item.get("richItemRenderer", {}).get("content", {})
        if "videoRenderer" in c:
            v = c["videoRenderer"]
            vid, title, ago = v["videoId"], v["title"]["runs"][0]["text"], v.get("publishedTimeText", {}).get("simpleText", "")
        elif "lockupViewModel" in c:
            v = c["lockupViewModel"]
            meta = v["metadata"]["lockupMetadataViewModel"]
            vid, title, ago = v["contentId"], meta["title"]["content"], json.dumps(meta.get("metadata", {}), ensure_ascii=False)
        else:
            continue
        m = AGO.search(ago)
        when = today - timedelta(days=int(m.group(1)) * DAYS[m.group(2)]) if m else today
        out.append({"id": vid, "title": text(title, 120), "date": str(when)})
    return out


def youtube(today):
    try:
        videos = parse_yt_feed(fetch(YT_FEED, tries=2))
    except Exception as err:
        print(f"YouTube 피드 대신 채널 화면을 읽음: {type(err).__name__}", file=sys.stderr)
        videos = []
    if not videos:
        videos = parse_yt_page(fetch(YT_PAGE).decode("utf-8"), today)
    if not videos:
        raise ValueError("YouTube 영상이 없습니다")
    return {"videos": videos[:3], "last7": sum(v["date"] >= since7(today) for v in videos), "daily": daily([v["date"] for v in videos], today)}


def control(_today):
    """Control First가 내보내는 숫자(summary.json). 대문 카드 숫자가 매핑을 따라 바뀐다."""
    c = json.loads(fetch(f"{CONTROL}summary.json"))
    if not c.get("isms"):
        raise ValueError("Control 숫자가 비었습니다")
    return {"count": c}


def search_lists():
    """대문 전체 찾기 목록. 각 사이트의 search.json을 모으고, 못 읽은 곳은 지금 공개된 목록의 그 사이트 몫을 쓴다."""
    def patch_list():
        reps = json.loads(fetch(f"{PATCH}data/reports/index.json"))["reports"]
        return [{"t": r["title"], "s": "리포트", "d": r["date"], "u": f'{PATCH}#/reports/{r["id"]}'} for r in reps]
    jobs = {"News": lambda: json.loads(fetch(f"{NEWS}search.json")),
            "Patch First": patch_list,
            "Control": lambda: json.loads(fetch(f"{CONTROL}search.json")),
            "Wiki": lambda: json.loads(fetch(f"{WIKI}search.json"))}
    live, out = None, []
    for g, job in jobs.items():
        try:
            got = [dict(x, g=g) for x in job() if x.get("t") and str(x.get("u", "")).startswith("https://")]
            if not got:
                raise ValueError("빈 목록")
        except Exception as err:
            print(f"::warning::{g} 찾기 목록을 읽지 못해 이전 값 사용: {type(err).__name__}", file=sys.stderr)
            if live is None:
                try:
                    live = json.loads(fetch(LIVE_SEARCH, tries=1))
                except Exception:
                    live = []
            got = [x for x in live if x.get("g") == g]
        out += [{k: text(v, 160) if k in ("t", "x") else v for k, v in x.items()} for x in got]
    return out


def collect(offline=False):
    today = datetime.now(KST).date()
    snap = json.loads((ROOT / "data" / "snapshot.json").read_text("utf-8"))
    if offline:
        return snap
    out, live = {}, None
    for name, job in (("patch", patch), ("news", news), ("youtube", youtube), ("control", control)):
        try:
            out[name] = job(today)
            print(f"{name}: 새로 가져옴")
        except Exception as e:   # 한쪽이 실패해도 대문은 계속 열려 있어야 한다
            print(f"::warning::{name} 수집 실패, 이전 값 사용: {type(e).__name__} {e}", file=sys.stderr)
            if live is None:
                try:
                    live = json.loads(fetch(LIVE, tries=1))
                except Exception:
                    live = {}
            out[name] = live.get(name) or snap.get(name)
    return out
