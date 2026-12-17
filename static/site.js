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

const soon = document.getElementById('soon');
if (soon) soon.textContent = soon.dataset.dues.split(',').filter((d) => d && left(d) >= 0 && left(d) <= 3).length;
