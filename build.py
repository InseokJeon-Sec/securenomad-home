"""대문 페이지를 dist/에 만든다.

python3 build.py            두 사이트에서 새 내용을 가져와 만든다
python3 build.py --offline  data/snapshot.json으로 만든다(화면 작업용)
"""
import json
import re
import shutil
import sys
from datetime import date, datetime, timedelta
from html import escape as e
from pathlib import Path

from collect import KST, collect, fetch, search_lists

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
SHIELD = ('<svg viewBox="16 10 96 110" aria-hidden="true"><path d="M64 10 112 26v38c0 30-22 48-48 56-26-8-48-26-48-56V26z" fill="#fff"/>'
          '<text x="64" y="68" font-family="Arial,Helvetica,sans-serif" font-weight="900" font-size="38" text-anchor="middle" letter-spacing="-2">SN</text>'
          '<path d="m46 82 10 8-10 8" fill="none" stroke="#1c4580" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/><rect x="62" y="94" width="20" height="6" rx="3"/></svg>')


def kday(d):
    d = date.fromisoformat(d)
    return f"{d.month}월 {d.day}일"


def left(due, today):
    n = (date.fromisoformat(due) - today).days
    return "오늘까지" if n == 0 else f"{n}일 남음"


# ---------- 지도 ----------
def stops(n, narrow=False):
    """거점 n개의 위치(%). 사이트가 늘면 길이 이어진다."""
    if n == 1:
        return [(50, 40)]
    if n == 2:
        return [(14, 62), (60, 34)]
    low, high = (68, 44) if narrow else (62, 34)   # 좁은 화면은 위쪽 거점의 이름을 위에 붙이므로 조금 내린다
    return [(10 + 74 * i / (n - 1), low if i % 2 == 0 else high) for i in range(n)]


def count(conf):
    """거점 수. 사이트들(News, Patch First, Wiki), 바깥 링크(YouTube), 프로필, Private 순서로 놓인다."""
    return 2 + len(conf["sites"]) + len(conf["links"])


def route(pts):
    x, y = pts[0]
    d = f"M-90 80C-50 92 {x - 14:g} {y} {x:g} {y}"
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        m = (x0 + x1) / 2
        d += f"C{m:g} {y0} {m:g} {y1} {x1:g} {y1}"
    x, y = pts[-1]
    return d + f"C{x + 12:g} {y} 150 2 190 6"


def map_css(n):
    """거점 위치와, 길이 거점에 닿는 시각(초). 마지막 거점 Private는 좁은 화면에서 빠지므로 따로 계산한다."""
    def rules(pts):
        return "".join(f".stop:nth-of-type({i + 1}){{left:{x:g}%;top:{y:g}%;--at:{(x + 15) / 135 * 3.04 - .05:.2f}s}}" for i, (x, y) in enumerate(pts))
    return f"{rules(stops(n))}\n@media (max-width:700px){{{rules(stops(n - 1, True))}}}"


THEME = ('<button class="theme" type="button" aria-label="밝게/어둡게 보기 전환" title="밝게/어둡게">'
         '<svg class="moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>'
         '<svg class="sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>')
FIND = ('<div class="find" role="search"><label class="sr" for="find">SecureNomad 전체에서 찾기</label>'
        '<input id="find" type="search" placeholder="전체 찾기: 사고, CVE, ISMS-P, 위키" autocomplete="off" spellcheck="false" aria-controls="hits" aria-expanded="false">'
        '<ul id="hits" class="hits" role="listbox" hidden></ul></div>')
PIP = '<i class="pip" aria-hidden="true"></i>'   # 최근 하루 안에 새 소식이 있는 거점
NEW = '<em class="sr">새 소식</em>'


def fresh(data, today):
    """최근 하루 안에 새 글, 리포트, 영상이 올라온 곳. 지도 거점에 점을 찍는다."""
    since = str(today - timedelta(days=1))
    out = set()
    posts = (data.get("news") or {}).get("posts") or []
    if posts and max(p["date"] for p in posts) >= since:
        out.add("news")
    report = (data.get("patch") or {}).get("report")
    if report and report["date"] >= since:
        out.add("patch")
    videos = (data.get("youtube") or {}).get("videos") or []
    if videos and videos[0]["date"] >= since:
        out.add("youtube")
    return out


def spark(days):
    """최근 7일 막대. 오늘 막대만 진하게. 숫자는 옆의 큰 글자와 화면 읽기용 문장이 맡는다."""
    top = max(max(days), 1)
    now = ' class="now"'
    bars = "".join(f'<rect x="{i * 12}" y="{28 - max(2, round(26 * n / top))}" width="8" height="{max(2, round(26 * n / top))}" rx="2"'
                   f'{now if i == 6 else ""}/>' for i, n in enumerate(days))
    return f'<svg class="spark" viewBox="0 0 80 28" width="80" height="28" aria-hidden="true">{bars}</svg>'


def tile(href, label, unit, src, out=False):
    """상황판 한 칸: 최근 7일 합계, 지난 7일 대비 증감, 일별 막대."""
    d = src.get("daily")
    n = sum(d[7:]) if d else src["last7"]
    if d:
        diff = n - sum(d[:7])
        delta = (f'<span class="delta">지난 7일보다 {"▲" if diff > 0 else "▼"}{abs(diff)}</span>' if diff
                 else '<span class="delta">지난 7일과 같음</span>')
        chart = spark(d[7:])
    else:
        delta = chart = ""
    tgt = ' target="_blank" rel="noopener"' if out else ""
    return (f'<li><a href="{e(href)}"{tgt}><span class="lbl">{e(label)}</span>'
            f'<b>{n:,}<small>{unit}</small></b>{delta}{chart}</a></li>')


def due_tile(url, patch, today):
    """가장 가까운 미국 연방기관(CISA KEV) 조치 기한. 남은 날짜는 site.js가 보는 날 기준으로 다시 센다."""
    items = [i for i in patch.get("items") or [] if date.fromisoformat(i["due"]) >= today]
    if not items:
        return ""
    first = items[0]
    same = sum(i["due"] == first["due"] for i in items)
    more = f" 외 {same - 1}건" if same > 1 else ""
    return (f'<li class="due-tile"><a href="{e(url)}#/{e(first["id"])}"><span class="lbl">가장 가까운 조치 기한</span>'
            f'<b data-due="{e(first["due"])}">{left(first["due"], today)}</b>'
            f'<span class="delta">{e(first["name"])}{more} · {kday(first["due"])}</span></a></li>')


def board(conf, data, today):
    """첫 화면 바로 아래 상황판: 최근 7일 동안 새로 나온 것과 가장 가까운 조치 기한, 그리고 전체 찾기."""
    url = {s["id"]: s["url"] for s in conf["sites"]}
    patch, news, yt = data.get("patch") or {}, data.get("news") or {}, data.get("youtube") or {}
    inc = news.get("incidents") or {}
    ch = next((x["url"] for x in conf["links"] if x["name"] == "YouTube"), "")
    tiles = []
    if "last7" in patch and "patch" in url:
        tiles.append(tile(url["patch"] + "#/list?pri=1", "즉시 조치 취약점", "건", patch))
    if "last7" in inc and "news" in url:
        tiles.append(tile(url["news"] + "incidents", "새로 공개된 보안 사고", "건", inc))
    if "last7" in news and "news" in url:
        tiles.append(tile(url["news"], "News·Notes 새 글", "편", news))
    if "last7" in yt and ch:
        tiles.append(tile(ch + "/videos", "YouTube 새 영상", "편", yt, out=True))
    if patch and "patch" in url:
        tiles.append(due_tile(url["patch"], patch, today))
    span = f'{kday(str(today - timedelta(days=6)))} ~ {kday(str(today))}'
    head = f'<div class="board-head"><h2>최근 7일 상황판</h2><span>{span}</span>{FIND}</div>'
    body = f'<ul class="tiles">{"".join(tiles)}</ul>' if tiles else ""
    return f'<section class="board" aria-label="최근 7일 상황판"><div class="wrap">{head}{body}</div></section>'


def youtube_card(conf, yt):
    """최신 영상 3편. 썸네일은 빌드할 때 내려받아 같은 주소에서 보여 준다(외부 요청 없음)."""
    ch = next((x for x in conf["links"] if x["name"] == "YouTube"), None)
    if not ch or not yt or not yt.get("videos"):
        return ""
    def shot(v):
        img = f'<img src="img/yt/{e(v["id"])}.jpg" alt="" width="320" height="180" loading="lazy" decoding="async">' if v.get("thumb") else ""
        return f'<span class="shot">{img}<i aria-hidden="true"></i></span>'
    vids = "".join(f'<li><a href="https://www.youtube.com/watch?v={e(v["id"])}" target="_blank" rel="noopener">{shot(v)}'
                   f'<b>{e(v["title"])}</b><time datetime="{e(v["date"])}">{kday(v["date"])}</time></a></li>' for v in yt["videos"])
    return f'''<article class="card yt">
<a class="cap" href="{e(ch["url"])}" target="_blank" rel="noopener"><h2>YouTube</h2><span class="open">채널 열기</span><p class="desc">{e(ch.get("desc", ""))}</p></a>
<section><h3>최신 영상</h3><ul class="videos">{vids}</ul></section>
</article>'''


def owner(conf):
    """맨 아래 운영자 소개. 사진과 배지는 프로필과 같은 자료를 쓴다."""
    p = json.loads((ROOT / "profile.json").read_text("utf-8"))["ko"]
    photo = f'<img src="{e(p["photo"]["src"])}" alt="" width="400" height="400" loading="lazy" decoding="async">' if p.get("photo") else ""
    badges = "".join(f"<li>{e(b)}</li>" for b in p["badges"])
    return f'''<section class="owner" aria-label="운영자"><div class="wrap">
<a class="me-card" href="about">{photo}<span><small>운영자</small><b>{e(p["name"])}</b><span>{e(p["tagline"])}</span></span></a>
<ul class="badges">{badges}</ul>
<a class="go" href="about">프로필 보기</a>
</div></section>'''


LOCK = '<svg class="lock" width="13" height="15" viewBox="0 0 13 15" aria-hidden="true"><path d="M3.5 6.5V4a3 3 0 0 1 6 0v2.5"/><rect x="1" y="6.5" width="11" height="7.5" rx="1.8"/></svg>'


def private(x):
    """운영자만 쓰는 곳. 로그인은 그쪽(Cloudflare Access)에서 막는다."""
    return f'<a class="private" href="{e(x["url"])}" rel="nofollow noreferrer" title="운영자 전용">{LOCK}{e(x["name"])}</a>'


# ---------- 카드 ----------
def row(href, lead, name, sub, attr=""):
    return (f'<li{attr}><a href="{e(href)}">{lead}<span class="what"><b>{e(name)}</b>'
            + (f"<span>{e(sub)}</span>" if sub else "") + "</span></a></li>")


def cap(s):
    """카드 윗부분. 이름, 설명, 버튼 어디를 눌러도 그 사이트로 간다."""
    return f'<a class="cap" href="{e(s["url"])}"><h2>{e(s["name"])}</h2><span class="open">열기</span><p class="desc">{e(s["desc"])}</p></a>'


def report_link(u, report):
    """Patch First 리포트 제목 위에 언제 리포트인지 적는다. 예: 12월 18일(금) 리포트"""
    d = date.fromisoformat(report["date"])
    when = f'{d.month}월 {d.day}일({"월화수목금토일"[d.weekday()]}) 리포트'
    return (f'<a class="report" href="{e(u)}#/reports/{e(report["id"])}">'
            f'<small><time datetime="{e(report["date"])}">{when}</time></small>{e(report["title"])}</a>')


def patch_card(s, d, today):
    u = s["url"]
    period = {"week": "이번 주", "month": "이번 달"}[d["fresh"]["period"]]
    soon = sum(0 <= (date.fromisoformat(x) - today).days <= 3 for x in d["dues"])
    items = [i for i in d["items"] if date.fromisoformat(i["due"]) >= today]
    rows = "".join(row(f"{u}#/{i['id']}", f'<span class="due{" hot" if (date.fromisoformat(i["due"]) - today).days < 2 else ""}">{left(i["due"], today)}</span>',
                       i["name"], i["line"], f' data-due="{e(i["due"])}"' + (" hidden" if n >= 5 else "")) for n, i in enumerate(items))
    report = d["report"]
    if report and (today - date.fromisoformat(report["date"])).days > 7:
        report = None
    asof = datetime.fromisoformat(d["asOf"].replace("Z", "+00:00")).astimezone(KST)
    return f'''<article class="card patch">
{cap(s)}
<section class="lead"><h3>{period} 현황</h3>
<div class="nums">
<a href="{e(u)}#/list?seen={d["fresh"]["period"]}&amp;pri=1"><b class="red">{d["fresh"]["n"]:,}<small>건</small></b>즉시 등급에 새로 오름</a>
<a href="{e(u)}"><b><span id="soon" data-dues="{e(",".join(d["dues"]))}">{soon}</span><small>건</small></b>3일 안에 조치 기한</a>
</div>
{report_link(u, report) if report else ""}
</section>
<section><h3>먼저 볼 제품과 조치 기한</h3>
<ul class="rows" id="dues">{rows}</ul><p class="none" id="none"{" hidden" if items else ""}>기한이 남은 항목이 없습니다.</p></section>
<section><h3>우선순위를 나누는 기준</h3>
<dl class="grades"><div><dt class="g1">즉시</dt><dd>실제 악용이 확인됨</dd></div><div><dt class="g2">우선</dt><dd>곧 악용될 가능성이 높음</dd></div><div><dt class="g3">계획</dt><dd>심각도 또는 징후가 있음</dd></div><div><dt class="g4">관찰</dt><dd>뚜렷한 위험 신호 없음</dd></div></dl>
<p class="note">CISA KEV, EPSS, NVD 등 공개 자료로 매일 갱신합니다. {asof.month}월 {asof.day}일 {asof:%H:%M} 기준이며, 조치 기한은 미국 연방기관에 적용되는 날짜입니다.</p></section>
</article>'''


def incidents_section(inc):
    """News의 보안 사고 아카이브: 최근 3건과 전체 건수. 자료가 없으면 칸을 숨긴다."""
    if not inc or not inc["recent"]:
        return ""
    def when(x):   # 공개일은 YYYY-MM-DD, YYYY-MM, 미상 중 하나
        return f"{int(x[5:7])}.{x[8:10]}" if len(x) == 10 else (f"{int(x[5:7])}월" if len(x) == 7 else "미상")
    rows = "".join(row(i["link"], f'<time datetime="{e(i["date"])}">{when(i["date"])}</time>', i["title"], i["sub"]) for i in inc["recent"])
    return (f'<section><h3>최근 보안 사고</h3><ul class="rows">{rows}</ul>'
            f'<a class="more" href="https://news.securenomad.kr/incidents">사고 사례 {inc["total"]}건 모두 보기'
            f'<span>국내 {inc["kr"]} · 해외 {inc["global"]}</span></a></section>')


def news_card(s, d, _today):
    b = d["brief"]
    md = lambda x: f"{int(x[5:7])}.{x[8:10]}"
    brief = f'''<section class="lead"><h3>최신 주간 브리핑</h3>
<a class="brief" href="{e(b["link"])}"><b>{e(b["headline"])}</b><span>{e(b["name"])}, {e(b["span"])}</span></a></section>''' if b else ""
    rows = "".join(row(p["link"], f'<time datetime="{e(p["date"])}">{md(p["date"])}</time>', p["name"], p["sub"]) for p in d["posts"][:3])   # 최근 보안 사고 칸이 생겨 새 글은 3개만
    return f'''<article class="card news">
{cap(s)}
{brief}
{incidents_section(d.get("incidents"))}
<section><h3>새 글</h3><ul class="rows">{rows}</ul></section>
<p class="feeds">RSS로 받아 보기 <a href="{e(s["url"])}rss.xml">News</a><a href="{e(s["url"])}notes/rss.xml">Notes</a></p>
</article>'''


def wiki_card(s, _d, _today):
    """위키는 매일 바뀌는 숫자가 없으므로 분야 목록을 넓게 보여 준다."""
    u = s["url"]
    fields = "".join(f'<li><a href="{e(u + path)}"><b>{e(n)}</b>{e(t)}</a></li>' for n, t, path in s["fields"])
    return f'''<article class="card wiki">
{cap(s)}
<section><h3>분야별로 보기</h3><ul class="fields">{fields}</ul></section>
</article>'''


def control_card(s, d, _today):
    """Control First는 매일 바뀌는 숫자가 없으므로 규모와 바로 찾기만 보여 준다. 숫자는 Control이 내보내는 summary.json을 따른다."""
    u = s["url"]
    c = (d or {}).get("count") or {}
    pairs = [(c["isms"], "ISMS-P 인증기준 항목"), (c["annex"], "ISO 27001 부속서 A 통제"), (c["laws"], "이어 둔 법령·기준")] if c.get("isms") else s["nums"]
    nums = "".join(f'<a href="{e(u)}"><b>{e(str(n))}<small>개</small></b>{e(t)}</a>' for n, t in pairs)
    fields = "".join(f'<li><a href="{e(u + path)}"><b>{e(n)}</b>{e(t)}</a></li>' for n, t, path in s["fields"])
    return f'''<article class="card control">
{cap(s)}
<section class="lead"><h3>ISMS-P ↔ ISO/IEC 27001:2022</h3><div class="nums">{nums}</div></section>
<section><h3>바로 찾기</h3><ul class="fields">{fields}</ul></section>
</article>'''


def plain_card(s, _d, _today):
    """전용 카드가 없는 새 사이트. sites.json에 이름, 주소, 설명만 적으면 나온다."""
    return f'''<article class="card plain">
{cap(s)}
</article>'''


CARDS = {"patch": patch_card, "news": news_card, "control": control_card, "wiki": wiki_card}


def head(conf, title, share, desc, ld, path="", lang="ko", js=False):
    """모든 페이지가 함께 쓰는 <head>. path는 사이트 주소 뒤에 붙는 경로다."""
    site, url = conf["url"], conf["url"] + path
    up = "../" * path.count("/")
    ld = json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c")
    alt = "".join(f'<link rel="alternate" hreflang="{h}" href="{e(site + p)}">\n' for h, p in (("ko", "about"), ("en", "en/about"), ("x-default", "about"))) if path else ""
    return f'''<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<meta name="theme-color" content="#1c4580">
<link rel="canonical" href="{e(url)}">
{alt}<meta property="og:type" content="website">
<meta property="og:locale" content="{"en_US" if lang == "en" else "ko_KR"}">
<meta property="og:site_name" content="{e(conf["title"])}">
<meta property="og:title" content="{e(share)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(site)}img/share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(conf["title"])}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{up}img/favicon.ico">
<link rel="apple-touch-icon" href="{up}img/app-180.png">
<link rel="manifest" href="{up}manifest.webmanifest">
<meta name="apple-mobile-web-app-title" content="{e(conf["title"])}">
<link rel="preload" href="{up}fonts/sn-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{up}site.css">
<script src="{up}theme.js"></script>
{f'<script src="{up}site.js" defer></script>' if js else ""}
<script type="application/ld+json">{ld}</script>
</head>
<body>
'''


def page(conf, data, today):
    sites, t = conf["sites"], conf["title"]
    new = fresh(data, today)
    paths = "".join(f'<path class="{c}" d="{route(stops(n, w))}" vector-effect="non-scaling-stroke"/>' for c, n, w in (("wide", count(conf), False), ("narrow", count(conf) - 1, True)))
    marks = "".join(f'<a class="stop" href="{e(s["url"])}"><svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true"><circle class="halo" cx="22" cy="22" r="20"/><circle class="ring" cx="22" cy="22" r="15"/><circle class="dot" cx="22" cy="22" r="6"/></svg>{PIP if s["id"] in new else ""}<span>{e(s["name"])}{NEW if s["id"] in new else ""}</span></a>' for s in sites)
    small = '<svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true"><circle class="halo" cx="22" cy="22" r="15"/><circle class="ring" cx="22" cy="22" r="9"/></svg>'
    # SecureNomad 밖으로 나가는 곳은 새 탭으로 열고 화살표를 붙인다
    marks += "".join(f'<a class="stop me" href="{e(x["url"])}" target="_blank" rel="noopener" aria-label="{e(x["name"])}{" 새 소식" if x["name"].lower() in new else ""} (새 탭에서 열림)">{small}{PIP if x["name"].lower() in new else ""}<span>{e(x["name"])}<svg class="out" width="11" height="11" viewBox="0 0 11 11" aria-hidden="true"><path d="M2 9 9 2M3.5 2H9v5.5"/></svg></span></a>' for x in conf["links"])
    marks += f'<a class="stop me" href="about">{small}<span>Profile</span></a>'
    own = conf["private"]
    marks += f'<a class="stop me own" href="{e(own["url"])}" rel="nofollow noreferrer" aria-label="{e(own["name"])} (운영자 전용)">{small}<span>{e(own["name"])}</span></a>'
    cards = "\n".join(CARDS.get(s["id"], plain_card)(s, data.get(s["id"]), today) for s in sites if s.get("card", True))   # card: false는 길 위 거점만
    cards += youtube_card(conf, data.get("youtube"))
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": t, "url": conf["url"], "description": conf["tagline"], "inLanguage": "ko",
          "publisher": {"@type": "Organization", "name": t, "url": conf["url"], "sameAs": [x["url"] for x in conf["links"]]}}
    return head(conf, f'{t} | {conf["topics"]}', t, conf["tagline"], ld, js=True) + f'''<header class="hero"><div class="wrap">
<h1>{SHIELD}<span>{e(t)}</span></h1>
<div class="say"><p>{e(conf["tagline"])}</p><div class="side"><p class="topics">&gt;_ {e(conf["topics"])}</p>{THEME}</div></div>
<nav class="map" aria-label="사이트"><svg class="route" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">{paths}</svg>{marks}</nav>
</div></header>
{board(conf, data, today)}
<main class="wrap cards">
{cards}
</main>
{owner(conf)}
<footer class="three"><div class="wrap"><p>{e(t)}</p>{private(conf["private"])}<a href="mailto:{e(conf["email"])}">{e(conf["email"])}</a></div></footer>
</body>
</html>
'''


# ---------- 프로필 ----------
OUT = '<svg class="out" width="11" height="11" viewBox="0 0 11 11" aria-hidden="true"><path d="M2 9 9 2M3.5 2H9v5.5"/></svg>'   # 바깥 링크 표시
def about(conf, p, lang):
    """profile.json의 한 언어를 about.html 또는 en/about.html로 만든다."""
    t, up = conf["title"], "../" if lang == "en" else ""
    other = ("ko", "../about", "한국어") if lang == "en" else ("en", "en/about", "English")
    mail = f'<a class="mail" href="mailto:{e(conf["email"])}">{e(conf["email"])}</a>'

    def thumb(src, name):
        """누르면 원본 크기로 열리는 작은 이미지."""
        return f'<a class="thumb" href="{up}{e(src)}"><img src="{up}{e(src)}" alt="{e(name)}" loading="lazy" decoding="async"></a>'

    def fact(title, sub, url="", img=""):
        head = (f'<a href="{e(url)}" target="_blank" rel="noopener">{e(title)}{OUT}</a>' if url else e(title))
        text = f"<div><b>{head}</b>{f'<span>{e(sub)}</span>' if sub else ''}</div>"
        return f'<li class="{"has-thumb" if img else ""}">{thumb(img, title) if img else ""}{text}</li>'

    def body(x):
        if "jobs" in x:
            return "".join(f'<div class="job"><h3>{e(org)}</h3><p class="role">{f"<span>{e(role)}</span>" if role else ""}<span>{e(when)}</span></p><p>{e(what)}</p></div>'
                           for org, role, when, what in x["jobs"])
        if "certs" in x:   # [이름, 발급기관, 이미지(선택)] — 이미지는 번호·날짜·서명을 지운 공개용
            return '<ul class="certs">' + "".join(f"<li>{thumb(c[2], c[0]) if len(c) > 2 else ''}<div><b>{e(c[0])}</b>{e(c[1])}</div></li>" for c in x["certs"]) + "</ul>"
        if "list" in x:    # [제목, 설명, 기사 링크(선택), 이미지(선택)]
            return '<ul class="facts">' + "".join(fact(*f) for f in x["list"]) + "</ul>"
        return f'<p>{e(x["contact"])}</p>{mail}'

    parts = "".join(f'<section><h2>{e(x["title"])}</h2><div>{body(x)}</div></section>' for x in p["sections"])
    ld = {"@context": "https://schema.org", "@type": "ProfilePage", "inLanguage": lang,
          "mainEntity": {"@type": "Person", "name": "전인석" if lang == "ko" else p["name"], "alternateName": "Inseok Jeon" if lang == "ko" else "전인석", "description": p["desc"], "url": conf["url"] + "about"}}
    links = "".join(f'<a href="{e(s["url"])}">{e(s["name"])}</a>' for s in conf["sites"])
    return head(conf, f'{p["name"]} | {t}', f'{p["name"]} | {t}', p["desc"], ld, path="en/about" if lang == "en" else "about", lang=lang) + f'''<header class="hero slim"><div class="wrap">
<div class="bar"><a class="home" href="{up or './'}" aria-label="{e(t)}">{SHIELD}<span>{e(t)}</span></a><span class="tools"><a class="lang" href="{other[1]}" lang="{other[0]}" hreflang="{other[0]}">{other[2]}</a>{THEME}</span></div>
<div class="who">{f'<img class="avatar" src="{up}{e(p["photo"]["src"])}" alt="{e(p["photo"]["alt"])}" width="400" height="400">' if p.get("photo") else ""}<div><h1>{e(p["name"])}</h1>
<p class="lede">{e(p["tagline"])}</p></div></div>
</div></header>
<main class="wrap profile">
<ul class="badges">{"".join(f"<li>{e(b)}</li>" for b in p["badges"])}</ul>
<div class="intro">{"".join(f"<p>{e(x)}</p>" for x in p["intro"])}</div>
{parts}
</main>
<footer><div class="wrap"><p>{e(t)}</p><div class="links">{links}</div></div></footer>
</body>
</html>
'''


def thumbs(data):
    """YouTube 썸네일을 dist/img/yt/에 내려받는다. 못 받으면 회색 칸만 보인다."""
    videos = (data.get("youtube") or {}).get("videos") or []
    if not videos:
        return
    (DIST / "img" / "yt").mkdir(parents=True, exist_ok=True)
    for v in videos:
        if not re.fullmatch(r"[\w-]{11}", v.get("id", "")):
            continue
        try:
            (DIST / "img" / "yt" / f'{v["id"]}.jpg').write_bytes(fetch(f'https://i.ytimg.com/vi/{v["id"]}/mqdefault.jpg', tries=2))
            v["thumb"] = True
        except Exception as err:
            print(f"썸네일을 받지 못함 {v['id']}: {type(err).__name__}", file=sys.stderr)


def main():
    conf = json.loads((ROOT / "sites.json").read_text("utf-8"))
    data = collect("--offline" in sys.argv)
    today = datetime.now(KST).date()
    shutil.rmtree(DIST, ignore_errors=True)
    shutil.copytree(ROOT / "static", DIST)
    css = DIST / "site.css"
    css.write_text(css.read_text("utf-8") + map_css(count(conf)) + "\n", "utf-8")
    thumbs(data)
    if "--offline" not in sys.argv:
        found = search_lists()
        (DIST / "search.json").write_text(json.dumps(found, ensure_ascii=False, separators=(",", ":")), "utf-8")
        print(f"찾기 목록 {len(found)}건")
    (DIST / "index.html").write_text(page(conf, data, today), "utf-8")
    profile = json.loads((ROOT / "profile.json").read_text("utf-8"))
    (DIST / "en").mkdir()
    (DIST / "about.html").write_text(about(conf, profile["ko"], "ko"), "utf-8")
    (DIST / "en" / "about.html").write_text(about(conf, profile["en"], "en"), "utf-8")
    (DIST / "data.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {conf['url']}sitemap.xml\n", "utf-8")
    (DIST / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{conf["url"]}</loc><lastmod>{today}</lastmod></url><url><loc>{conf["url"]}about</loc></url><url><loc>{conf["url"]}en/about</loc></url></urlset>\n', "utf-8")
    print(f"dist 완성: {today}, 사이트 {len(conf['sites'])}개")


if __name__ == "__main__":
    main()
