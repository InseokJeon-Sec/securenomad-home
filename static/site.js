// 남은 날짜와 "3일 안에" 건수를 보는 날 기준으로 다시 계산한다. 자동 갱신이 늦어도 날짜는 맞아야 한다.
const today = Date.parse(new Intl.DateTimeFormat('sv-SE', {timeZone: 'Asia/Seoul'}).format(new Date()));
const left = (due) => Math.round((Date.parse(due) - today) / 864e5);

let shown = 0;
for (const li of document.querySelectorAll('#dues [data-due]')) {
  const n = left(li.dataset.due), tag = li.querySelector('.due');
  li.hidden = n < 0 || shown >= 5;
  if (!li.hidden) shown += 1;
  tag.textContent = n === 0 ? '오늘까지' : `${n}일 남음`;
  tag.classList.toggle('hot', n < 2);
}
const none = document.getElementById('none');
if (none) none.hidden = shown > 0;

// 상황판의 "가장 가까운 조치 기한"도 보는 날 기준으로 다시 센다. 지났으면 칸을 숨긴다.
for (const b of document.querySelectorAll('.due-tile [data-due]')) {
  const n = left(b.dataset.due);
  if (n < 0) b.closest('.due-tile').hidden = true;
  else b.textContent = n === 0 ? '오늘까지' : `${n}일 남음`;
}

const soon = document.getElementById('soon');
if (soon) soon.textContent = soon.dataset.dues.split(',').filter((d) => d && left(d) >= 0 && left(d) <= 3).length;

// 전체 찾기. 처음 칸을 누를 때 search.json(각 사이트 목록을 대문 빌드가 모은 것)을 한 번 받아 브라우저 안에서만 찾는다.
const find = document.getElementById('find');
const hits = document.getElementById('hits');
if (find && hits) {
  let list = null, loading = null, shown = [], cur = -1;
  const load = () => loading || (loading = fetch('search.json').then((r) => r.json()).then((d) => {
    list = d.map((x) => ({...x, k: `${x.t} ${x.x || ''} ${x.s || ''} ${x.g}`.toLowerCase()}));
  }).catch(() => { list = []; }));
  const close = () => { hits.hidden = true; find.setAttribute('aria-expanded', 'false'); cur = -1; };
  const mark = (i) => {
    [...hits.children].forEach((li, n) => li.setAttribute('aria-selected', n === i ? 'true' : 'false'));
    cur = i;
  };
  const show = () => {
    const q = find.value.trim().toLowerCase();
    hits.replaceChildren();
    if (!q || !list) return close();
    const words = q.split(/\s+/);
    shown = list.filter((x) => words.every((w) => x.k.includes(w)))
      .map((x) => ({x, r: (x.t.toLowerCase().includes(q) ? 0 : 2) + (x.t.toLowerCase().startsWith(words[0]) ? 0 : 1)}))
      .sort((a, b) => a.r - b.r || String(b.x.d || '').localeCompare(String(a.x.d || '')))
      .slice(0, 8).map((y) => y.x);
    if (!shown.length) {
      const li = document.createElement('li');
      li.className = 'empty';
      li.textContent = '찾는 글이 없습니다.';
      hits.append(li);
    }
    for (const x of shown) {
      const li = document.createElement('li');
      li.setAttribute('role', 'option');
      const a = document.createElement('a');
      a.href = x.u;
      const g = document.createElement('span');
      g.className = 'g';
      g.textContent = x.g;
      const b = document.createElement('b');
      b.textContent = x.t;
      const s = document.createElement('span');
      s.className = 's';
      s.textContent = [x.s, x.d].filter(Boolean).join(' · ');
      a.append(g, b, s);
      li.append(a);
      hits.append(li);
    }
    hits.hidden = false;
    find.setAttribute('aria-expanded', 'true');
    cur = -1;
  };
  find.addEventListener('focus', () => { load().then(show); }, {once: false});
  find.addEventListener('input', () => { if (list) show(); else load().then(show); });
  find.addEventListener('keydown', (ev) => {
    const n = shown.length;
    if (ev.key === 'ArrowDown' && n) { ev.preventDefault(); mark((cur + 1) % n); }
    else if (ev.key === 'ArrowUp' && n) { ev.preventDefault(); mark((cur - 1 + n) % n); }
    else if (ev.key === 'Enter' && n) { ev.preventDefault(); location.href = shown[Math.max(cur, 0)].u; }
    else if (ev.key === 'Escape') { close(); }
  });
  document.addEventListener('click', (ev) => { if (!ev.target.closest('.find')) close(); });
  if (location.hash === '#find') find.focus();   // 404 페이지의 "전체에서 찾기" 링크
}
