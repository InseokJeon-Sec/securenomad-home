# SecureNomad 대문

[securenomad.kr](https://securenomad.kr) 첫 화면입니다. [Patch First](https://patch.securenomad.kr), [News](https://news.securenomad.kr), [Wiki](https://wiki.securenomad.kr)를 소개하고, Patch First와 News의 최신 내용을 하루 네 번 가져와 보여 줍니다.

Python 3.11 이상의 표준 라이브러리만 씁니다. 따로 설치할 것은 없습니다.

```
python3 build.py             # 두 사이트에서 새 내용을 가져와 dist/에 만든다
python3 build.py --offline   # data/snapshot.json으로 만든다(화면 작업용)
python3 -m unittest          # 고르는 규칙과 화면 출력 확인
python3 -m http.server -d dist
```

| 파일 | 하는 일 |
|---|---|
| `sites.json` | 이름, 소개 문장, 연락처, 사이트 목록 |
| `profile.json` | 프로필 내용(한국어, 영어). `/about`과 `/en/about`이 된다. 한쪽을 고치면 다른 쪽도 고친다 |
| `collect.py` | Patch First 데이터와 News RSS에서 보여 줄 내용 추리기 |
| `build.py` | 페이지 만들기(지도, 카드, 프로필) |
| `static/` | 모양(`site.css`), 남은 날짜 계산(`site.js`), 글꼴, 그림 |
| `data/snapshot.json` | 두 사이트를 읽지 못할 때 마지막으로 쓰는 값 |
| `.github/workflows/deploy.yml` | Push할 때와 하루 네 번 자동 배포 |

## 새 사이트 추가

`sites.json`의 `sites`에 `id`, `name`, `url`, `desc`를 적으면 지도 거점과 기본 카드가 함께 늘어납니다. 그 사이트의 최신 내용까지 보여 주려면 `collect.py`에 수집 함수를, `build.py`의 `CARDS`에 전용 카드를 추가합니다.

`links`는 카드 없이 길 끝에 작은 거점으로만 나오는 바깥 주소(YouTube)입니다. 새 탭으로 열립니다. `private`은 운영자 전용 링크로, 길 끝(폭 700px 이하에서는 숨김)과 하단에 흐리게 나옵니다.

## 보여 주는 규칙

- **이번 주 현황:** 월요일부터 즉시 등급에 새로 오른 건수. 아직 없으면 이번 달 건수
- **먼저 볼 제품:** 조치 기한이 남은 것 중 기한이 가까운 순. 같은 날이면 리포트에서 다룬 순서, EPSS가 높은 순
- **리포트 제목:** 최근 7일 안에 나온 것만
- 한쪽 사이트를 읽지 못하면 지금 공개된 값을 그대로 둡니다

## 글꼴

`sn-sans.woff2`는 Pretendard에서 자주 쓰는 글자만 남기고 이름을 바꾼 것이고, `mono.woff2`는 JetBrains Mono의 일부입니다. 둘 다 SIL Open Font License 1.1을 따릅니다(`static/fonts/`).
