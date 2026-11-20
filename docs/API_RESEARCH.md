# API_RESEARCH — 외부 API 조사

검증일: 2026-11-20 · 방법: curl GET (Origin: http://localhost:5173 헤더 포함). 읽기 전용 요청만 사용.

## 검증 범위
- **실측함**: 상태 코드, CORS 헤더, 응답 구조, 오류 응답.
- **실측하지 않음**: 호출 한도 초과 동작(상대 서버 부담 때문에 시도하지 않음).
- **공식 문서로 확인함 (2026-11-20, Phase 2)**: 한도·출처 표기 조건. 아래 "공식 문서" 표시. WebFetch가 페이지를 요약한 결과이므로 NF3007 최종 제출 전 원문 재확인 권장.

## 1. TVMaze — https://api.tvmaze.com
| 항목 | 결과 |
|---|---|
| 인증 | 없음 |
| CORS | `access-control-allow-origin: *` (실측) |
| 캐시 | `cache-control: public, max-age=3600` (실측) |
| 엔드포인트 | `GET /search/shows?q=`, `/shows/{id}`, `/shows/{id}/episodes`, `/schedule?country=&date=` (200 실측) |
| 검색 응답 | `[{score, show:{id,name,genres,status,runtime,averageRuntime,premiered,rating,...}}]` |
| 에피소드 | `id,name,season,number,airdate,airstamp,runtime,rating,image,summary` |
| 실측 | Stranger Things(id 2993): 42편, runtime null 0건. show.runtime은 null, averageRuntime 65 |
| 오류 | 없는 id → HTTP 404 |
| 한도 | **공식 문서**: IP당 최소 20회/10초, 초과 시 HTTP 429(몇 초 대기 후 재시도 권고). 응답은 로드밸런서에서 60분 캐시 |
| 라이선스 | **공식 문서**: CC BY-SA. TVmaze 출처 표기(링크) 필요, ShareAlike 준수. 상업 이용 조항은 명시 없음 |
| 리스크 | 에피소드 runtime/number가 null일 수 있음(스페셜 등). 임의 값 대체 금지 → NO_RUNTIME 처리 |

## 2. Sunrise-Sunset — https://api.sunrise-sunset.org/json
| 항목 | 결과 |
|---|---|
| 인증 | 없음 |
| CORS | `*` (실측) |
| 요청 | `?lat&lng&date=YYYY-MM-DD&formatted=0` |
| **formatted=0** | UTC ISO: 서울 2026-11-21 → `sunrise: 2026-11-20T22:17:45+00:00` (= KST 07:17:45). 날짜 포함이라 **이 모드만 사용** |
| 기본 모드 | `"7:17:45 AM"` 문자열 + `tzid` → 날짜 없음, 사용 금지 |
| 응답 | `{results:{sunrise,sunset,solar_noon,day_length,*_twilight_*}, status:"OK", tzid}` |
| 오류 | 잘못된 lat → HTTP 400 `{"results":"","status":"INVALID_REQUEST"}` |
| 한도/약관 | **공식 문서**: "합리적인 요청량"에 무료, 너무 빠르면 HTTP 429 + `Retry-After`. 데이터 출처 Sunrise-Sunset.org를 **사용자가 볼 수 있는 곳에 표기**해야 함 |
| v1 상태 | 공식 문서: v1은 "영구 지원", 폐기 일정 없음. 응답 헤더에 `link: <.../v2>; rel="successor-version"` (실측) |
| **v2 (채택 권장)** | `GET https://api.sunrise-sunset.org/v2?lat&lng&date` (`/v2/json`은 404 — 실측). 응답 `{date, tzid:"Asia/Seoul", utc_offset:"+09:00", sunrise:"2026-11-21T07:17:38+09:00", sun_status:"normal", ...}` (서울·런던 실측). **IANA 시간대와 오프셋 포함 ISO를 직접 제공** → 경도 기반 시간대 추정 불필요 |
| v2 극야 | 실측(스발바르 2026-12-21): `sunrise: null, sunset: null, sun_status: "polar_night"` → 일출 없는 날은 `sun_status`로 분기해 "판정 불가" 처리 |
| v2 오류 | 실측: HTTP 400 `{"error":"invalid_lat","message":"...","docs":"..."}` |
| 파라미터 | `date`(YYYY-MM-DD/today/tomorrow), `date_start`/`date_end`(최대 366일), `tz`(IANA, 잘못되면 400), `time_format`(iso8601 기본/unix) |

## 3. Open-Meteo — https://api.open-meteo.com
| 항목 | 결과 |
|---|---|
| 인증 | 없음 (무료는 비상업용) |
| CORS | `*`, 메서드 GET/POST/OPTIONS (실측) |
| 요청 | `/v1/forecast?latitude&longitude&hourly=temperature_2m,precipitation_probability,cloud_cover&timezone=Asia/Seoul&start_date&end_date` |
| 응답 | `{latitude,longitude,utc_offset_seconds,timezone,timezone_abbreviation,hourly_units,hourly:{time[],...}}` |
| 실측 | 서울 2026-11-21 00시: 기온 -2.7°C, 강수확률 0%, 구름 5% |
| 오류 | 잘못된 좌표 → HTTP 400 `{"error":true,"reason":"Latitude must be in range..."}` |
| 한도 | **공식 문서(무료)**: 600회/분, 5,000회/시간, 10,000회/일. **무료 티어는 상업 이용 금지** |
| 라이선스 | **공식 문서**: CC BY 4.0, 출처 표기 필수 |

## 4. Photon (기존 코드가 사용하는 geocoding) — https://photon.komoot.io/api/
- 실측: 200, `Access-Control-Allow-Origin: *`.
- **공식 문서(README)**: 합리적 요청량이면 사용 가능하나 "과도한 사용은 제한 또는 차단", **가용성 보장 없음**, 대량 사용은 자체 인스턴스 권고. 구체적 수치 없음.
- 도시 검색은 Commander가 입력할 때만 호출하고 결과를 서버에 캐시한다. 대체안(Open-Meteo Geocoding API 등)은 실측하지 않았으므로 미검증.

## 5. 설계에 미치는 결론
1. 세 API 모두 키 없음 + CORS 허용 → 기술적으로 프론트 직접 호출도 가능하나, PDF 요구(Tool 래핑, 로그, LLM 키)로 **백엔드 경유**.
2. 일출은 **v2 엔드포인트**(IANA tzid + 오프셋 ISO) 사용. v1 `formatted=0`은 폴백으로만 고려. 극야/백야(`sun_status`)는 "판정 불가".
2-1. 화면에 TVmaze·Sunrise-Sunset.org·Open-Meteo 출처를 표기한다(라이선스/약관 요구).
3. 날짜 하나 요청에 일출 API는 1회. 같은 (좌표, 날짜) 조합은 캐시해 중복 호출 방지.
4. TVMaze 응답은 시간 단위 캐시 가능 → 서버 메모리 캐시(TTL) 적용.
5. 세 API의 오류 형식이 서로 달라(404 / 400+status / 400+error) Tool 계층에서 `ok/error(code,message)`로 정규화.

## 6. Sunrise-Sunset v1 vs v2 비교 (2026-11-20 실측, v2 채택)

| 항목 | v1 `/json?...&formatted=0` | v2 `/v2?...` |
|---|---|---|
| 시간대 | `tzid: "UTC"` — 도시의 IANA 이름 없음 | **`tzid: "Asia/Seoul"` + 지역 오프셋 ISO** (`07:17:38+09:00`) |
| 극야(스발바르 12/21) | **`sunrise: "1970-01-01T00:00:00+00:00"`, `status: "OK"`** — 가짜 값을 정상처럼 반환 | `sunrise: null`, `sun_status: "polar_night"` |
| 날짜 범위 | 날짜 1개 | `date_start`~`date_end` (최대 366일), 이틀치를 1회 호출로 |
| 오류 | 400 `{"status":"INVALID_REQUEST"}` | 400 `{"error":"invalid_lat","message":...}` |
| 응답 시간(5회, 서울) | 0.40~0.92초 | 0.30~0.62초 (이틀치 포함) |
| 같은 날 일출 값 | 07:17:45 | 07:17:38 (7초 차이, 계산 방식 차이로 추정) |
| 폐기 | 문서상 "영구 지원", `link: rel="successor-version"` 헤더로 v2 안내 | — |

**결론**: v1을 그대로 쓰면 극야·백야에서 1970년 일출을 정상 응답으로 받아 판정이 조용히 틀린다. v2는 시간대 이름과 일출 없음을 명시한다. v2로 전환했고(`tools.SUNRISE`), 일출이 없으면 `NO_SUNRISE`로 판단을 거부한다.

## 7. Phase 4 실 API 검증 결과 (백엔드를 통한 호출, 2026-11-20)

| 확인 | 결과 |
|---|---|
| TVMaze 검색 | "stranger things" → id 2993 외 3건 |
| TVMaze 상세·시즌 | 5개 시즌(8·9·8·9·8화), 평균 러닝타임 65분(표시용) |
| TVMaze 에피소드 | 시즌 1: 49·56·52·51·53·47·42·55분(합 405분), runtime null 없음 |
| Sunrise v2 (서울, 11/20 23:00 시작) | 마감 `2026-11-21T07:17:38+09:00`, tz `Asia/Seoul` |
| Open-Meteo (서울 11/21 03시) | -3.8°C, 강수 0mm, 구름 0%, 맑음 |
| 판정 (서울 23:00, 시즌 1 전체) | SUCCESS, 종료 05:45, 여유 92분, 시작 가능 최종 `00:32:38` |
| 오류: 없는 작품 | 404 / 예보 범위 밖(2027-06) 404 NO_RESULT / 극야 422 NO_SUNRISE / DST 존재하지 않는 시각 400 / 없는 도시 404 |
| Photon 응답 시간 | 호출당 약 1.1~1.2초 (가장 느림 → 서버 캐시 10분으로 완화) |
| 발견한 문제 | Photon이 "New York"에 도시+주를 함께 반환 → 기존 모호성 검사가 정상 입력을 거부 → 도시 우선 규칙 추가 |


## 약관 재확인 (Phase 8.1, 2026-11-20)

README 의 표와 같다. 확인한 페이지: TVMaze https://www.tvmaze.com/api · Sunrise-Sunset https://sunrise-sunset.org/api · Open-Meteo https://open-meteo.com/en/terms · Photon https://github.com/komoot/photon . 확인 도구가 페이지를 요약해 돌려주는 방식이라 원문 전체를 대조하지는 못했다(검토 필요).
- 새로 확인한 것: TVMaze·Sunrise-Sunset 모두 상업 이용에 대한 명시가 없다. Open-Meteo 무료 API 는 비상업 용도만 허용한다. Photon 은 수치 한도가 없고 가용성을 보장하지 않는다.


## 약관 원문 대조 (최종 감사, 2026-11-20)

각 페이지의 원문 HTML 을 내려받아 문구를 확인했다(요약 도구가 아님). 결과는 README 의 표와 같다. 이전 기록(Phase 8.1)의 ‘TVMaze 상업 이용: 명시 없음’은 틀렸다 — 원문은 CC BY-SA 조건하에 ‘for any purpose’ 라고 쓴다. 새로 확인한 것: Open-Meteo 는 **데이터가 표시되는 위치 옆**에 링크를 요구하고, OpenStreetMap 데이터(Photon 결과)에는 OSM 표기와 ODbL 명시 의무가 있다. 둘 다 현재 UI 에 없다.
