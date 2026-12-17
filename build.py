"""대문 페이지를 dist/에 만든다.

python3 build.py            두 사이트에서 새 내용을 가져와 만든다
python3 build.py --offline  data/snapshot.json으로 만든다(화면 작업용)
"""
import json
import shutil
import sys
from datetime import date, datetime
from html import escape as e
from pathlib import Path

from collect import KST, collect

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
SHIELD = ('<svg width="32" height="32" viewBox="0 0 128 128" aria-hidden="true"><path d="M64 10 112 26v38c0 30-22 48-48 56-26-8-48-26-48-56V26z" fill="#fff"/>'
          '<text x="64" y="68" font-family="Arial,Helvetica,sans-serif" font-weight="900" font-size="38" text-anchor="middle" letter-spacing="-2">SN</text>'
          '<path d="m46 82 10 8-10 8" fill="none" stroke="#1c4580" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/><rect x="62" y="94" width="20" height="6" rx="3"/></svg>')


def kday(d):
    d = date.fromisoformat(d)
    return f"{d.month}월 {d.day}일"


def left(due, today):
    n = (date.fromisoformat(due) - today).days
    return "오늘까지" if n == 0 else f"{n}일 남음"


# ---------- 지도 ----------
def stops(n):
    """거점 n개의 위치(%). 사이트가 늘면 길이 이어진다."""
    if n == 1:
        return [(50, 40)]
    if n == 2:
        return [(25, 60), (73, 26)]
    return [(14 + 72 * i / (n - 1), 60 if i % 2 == 0 else 24) for i in range(n)]


def route(pts):
    x, y = pts[0]
    d = f"M-90 80C-50 92 {x - 14:g} {y} {x:g} {y}"
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        m = (x0 + x1) / 2
        d += f"C{m:g} {y0} {m:g} {y1} {x1:g} {y1}"
    x, y = pts[-1]
    return d + f"C{x + 12:g} {y} 150 2 190 6"


def map_css(pts):
    return "".join(f".stop:nth-of-type({i + 1}){{left:{x:g}%;top:{y:g}%}}" for i, (x, y) in enumerate(pts))


# ---------- 카드 ----------
def row(href, lead, name, sub, attr=""):
    return (f'<li{attr}><a href="{e(href)}">{lead}<span class="what"><b>{e(name)}</b>'
            + (f"<span>{e(sub)}</span>" if sub else "") + "</span></a></li>")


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
<div><h2>{e(s["name"])}</h2><p class="desc">{e(s["desc"])}</p></div>
<section class="lead"><h3>{period} 현황</h3>
<div class="nums">
<a href="{e(u)}#/list?seen={d["fresh"]["period"]}&amp;pri=1"><b class="red">{d["fresh"]["n"]:,}<small>건</small></b>즉시 등급에 새로 오름</a>
<a href="{e(u)}"><b><span id="soon" data-dues="{e(",".join(d["dues"]))}">{soon}</span><small>건</small></b>3일 안에 조치 기한</a>
</div>
{f'<a class="report" href="{e(u)}#/reports/{e(report["id"])}">{e(report["title"])}</a>' if report else ""}
</section>
<section><h3>먼저 볼 제품과 조치 기한</h3>
<ul class="rows" id="dues">{rows}</ul><p class="none" id="none"{" hidden" if items else ""}>기한이 남은 항목이 없습니다.</p></section>
<section><h3>우선순위를 나누는 기준</h3>
<dl class="grades"><div><dt class="g1">즉시</dt><dd>실제 악용이 확인됨</dd></div><div><dt class="g2">우선</dt><dd>곧 악용될 가능성이 높음</dd></div><div><dt class="g3">계획</dt><dd>심각도 또는 징후가 있음</dd></div><div><dt class="g4">관찰</dt><dd>뚜렷한 위험 신호 없음</dd></div></dl>
<p class="note">CISA KEV, EPSS, NVD 등 공개 자료로 매일 갱신합니다. {asof.month}월 {asof.day}일 {asof:%H:%M} 기준이며, 조치 기한은 미국 연방기관에 적용되는 날짜입니다.</p></section>
<a class="open" href="{e(u)}">{e(s["name"])} 열기</a>
</article>'''


def wiki_card(s, d, _today):
    u, b = s["url"], d["brief"]
    md = lambda x: f"{int(x[5:7])}.{x[8:10]}"
    brief = f'''<section class="lead"><h3>최신 주간 브리핑</h3>
<a class="brief" href="{e(b["link"])}"><b>{e(b["headline"])}</b><span>{e(b["name"])}, {e(b["span"])}</span></a></section>''' if b else ""
    rows = "".join(row(p["link"], f'<time datetime="{e(p["date"])}">{md(p["date"])}</time>', p["name"], p["sub"]) for p in d["posts"])
    fields = "".join(f'<li><a href="{e(u + path)}"><b>{e(n)}</b>{e(t)}</a></li>' for n, t, path in s["fields"])
    return f'''<article class="card wiki">
<div><h2>{e(s["name"])}</h2><p class="desc">{e(s["desc"])}</p></div>
{brief}
<section><h3>새 글</h3><ul class="rows">{rows}</ul></section>
<section><h3>분야별로 보기</h3><ul class="fields">{fields}</ul></section>
<a class="open" href="{e(u)}">{e(s["name"])} 열기</a>
</article>'''


def plain_card(s, _d, _today):
    """전용 카드가 없는 새 사이트. sites.json에 이름, 주소, 설명만 적으면 나온다."""
    return f'''<article class="card plain">
<div><h2>{e(s["name"])}</h2><p class="desc">{e(s["desc"])}</p></div>
<a class="open" href="{e(s["url"])}">{e(s["name"])} 열기</a>
</article>'''


CARDS = {"patch": patch_card, "wiki": wiki_card}


def page(conf, data, today):
    sites, t = conf["sites"], conf["title"]
    pts = stops(len(sites))
    links = "".join(f'<a href="{e(s["url"])}">{e(s["name"])}</a>' for s in sites)
    marks = "".join(f'<a class="stop" href="{e(s["url"])}"><svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true"><circle class="halo" cx="22" cy="22" r="20"/><circle class="ring" cx="22" cy="22" r="15"/><circle class="dot" cx="22" cy="22" r="6"/></svg><span>{e(s["name"])}</span></a>' for s in sites)
    cards = "\n".join(CARDS.get(s["id"], plain_card)(s, data.get(s["id"]), today) for s in sites)
    ld = json.dumps({"@context": "https://schema.org", "@type": "WebSite", "name": t, "url": conf["url"], "description": conf["tagline"], "inLanguage": "ko"}, ensure_ascii=False).replace("<", "\\u003c")
    return f'''<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'">
<title>{e(t)} | {e(conf["topics"])}</title>
<meta name="description" content="{e(conf["tagline"])}">
<meta name="theme-color" content="#1c4580">
<link rel="canonical" href="{e(conf["url"])}">
<meta property="og:type" content="website">
<meta property="og:locale" content="ko_KR">
<meta property="og:site_name" content="{e(t)}">
<meta property="og:title" content="{e(t)}">
<meta property="og:description" content="{e(conf["tagline"])}">
<meta property="og:url" content="{e(conf["url"])}">
<meta property="og:image" content="{e(conf["url"])}img/share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="등고선 지도 위에 놓인 {e(t)} 이름">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="img/favicon.ico">
<link rel="apple-touch-icon" href="img/logo192.png">
<link rel="preload" href="fonts/sn-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="site.css">
<script src="site.js" defer></script>
<script type="application/ld+json">{ld}</script>
</head>
<body>
<header class="hero"><div class="wrap">
<div class="top"><a class="brand" href="./" aria-label="{e(t)} 첫 화면">{SHIELD}<span>{e(t)}</span></a><nav aria-label="사이트">{links}</nav></div>
<nav class="map" aria-label="사이트 지도"><svg class="route" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="{route(pts)}" vector-effect="non-scaling-stroke"/></svg>{marks}</nav>
<h1>{e(t)}</h1>
<div class="say"><p>{e(conf["tagline"])}</p><p class="topics">&gt;_ {e(conf["topics"])}</p></div>
</div></header>
<main class="wrap cards">
{cards}
</main>
<footer><div class="wrap"><p>{e(t)}</p><a href="mailto:{e(conf["email"])}">{e(conf["email"])}</a></div></footer>
</body>
</html>
'''


def main():
    conf = json.loads((ROOT / "sites.json").read_text("utf-8"))
    data = collect("--offline" in sys.argv)
    today = datetime.now(KST).date()
    shutil.rmtree(DIST, ignore_errors=True)
    shutil.copytree(ROOT / "static", DIST)
    css = DIST / "site.css"
    css.write_text(css.read_text("utf-8") + map_css(stops(len(conf["sites"]))) + "\n", "utf-8")
    (DIST / "index.html").write_text(page(conf, data, today), "utf-8")
    (DIST / "data.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {conf['url']}sitemap.xml\n", "utf-8")
    (DIST / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{conf["url"]}</loc><lastmod>{today}</lastmod></url></urlset>\n', "utf-8")
    print(f"dist 완성: {today}, 사이트 {len(conf['sites'])}개")


if __name__ == "__main__":
    main()
