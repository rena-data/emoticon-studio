# 이모티콘 스튜디오 (Emoticon Studio)

스케치 한 장을 올리면 플랫폼 규격에 맞춘 이모티콘 세트를 **자동 검수·규격 보정·개별 PNG/ZIP**으로 만들어주는 무료 자동화 웹 스튜디오.

- **라이브 서비스**: https://emoticon-studio-ieqs.onrender.com (헬스체크: `/health`)
- **운영 비용**: `$0/mo` — Render Free 플랜(`render.yaml`) + **프롬프트 내보내기(`prompt_export`)** 아키텍처
- **품질 보증**: `pytest` **94 passed** · `ruff` **0 errors** · GitHub Actions CI (`.github/workflows/ci.yml`)

---

## 왜 무료인가? (Zero-Cost 프롬프트 내보내기 아키텍처)

이모티콘 제작 파이프라인에서 비용이 드는 단계는 "픽셀 생성(이미지 생성 API)"뿐이므로, **프롬프트 내보내기** 방식으로 완전 무료로 동작한다:

1. 스케치 업로드 + 플랫폼 선택(10종) + (선택) 화풍·의상 소품 지정
2. 서버가 스케치를 **무료 Gemini 비전**으로 분석 → 캐릭터 DNA + N개 프롬프트 + 규격표 생성
3. 사용자가 프롬프트를 **무료 ChatGPT/Gemini 웹**에 붙여넣어 이미지 생성 (일관성 가이드 제공)
4. 생성 이미지 업로드(개별·`Ctrl+V` 붙여넣기·**그리드 시트 자동 분리**) → 배경제거·규격변환·흰 테두리·1클릭 납품 보정
5. **검수 페이지**(서버 자동 검수·다크/라이트 카톡 말풍선 미리보기·제출 체크리스트)에서 확인 후 **원클릭 ZIP 다운로드**

---

## 주요 기능 및 업그레이드

### 1. 규격 단일 소스 & 프롬프트 스튜디오
- **10개 플랫폼 규격 단일 소스 (`emoticon/specs.py`)**: 캔버스 크기·개수·DPI·여백(`margin`)·대표/탭 규격·용량 상한(`max_bytes`)을 `PLATFORMS` 한 곳에서 관리해 백엔드·검수기·보정기·프론트 전체에 자동 전파.
- **스케치로 세트 만들기**: 캐릭터 화풍 예시카드(귀여운/두꺼운/미니멀/플랫/픽셀/애니풍/크레용/레트로)·의상 소품 지정·테마/페르소나 기반 상황 샘플링.
- **이미지 만들기 (17종 예술 화풍)**: 주제 + 17종 예술 화풍 조합으로 무료 웹에 붙여넣을 단일 이미지 프롬프트 조립 (API 호출 없음).
- **인스타툰 만들기**: 이야기 입력 → 무료 Gemini로 컷 분할 + 컷별 프롬프트 → 업로드 컷을 4:5(1080×1350) 또는 1:1(1080×1080) 캐러셀 슬라이드로 합성 (말풍선 자리 가이드·1컷/4컷 레이아웃).

### 2. 순수 Pillow 경량 이미지 파이프라인 & 보안
- **순수 Pillow 가장자리 Flood-Fill 배경 제거 (`_edge_bg_remove`)**: 무거운 `numpy`/`rembg` 의존성 없이 네 코너가 균일한 단색 배경을 자동 감지해 투명화하며, 내부 텍스트·선 픽셀을 원본 그대로 보존 (`rembg`는 복잡한 배경용 선택 의존성).
- **40M px 이미지 폭탄 방지 (`open_image()`)**: `MAX_IMAGE_PIXELS = 40_000_000`(~6324×6324) 해상도 상한으로 Decompression Bomb(OOM) 차단, EXIF 방향 자동 보정, 손상 이미지 검증(`InvalidImageError`).
- **보안 및 안정성**: CSP·HSTS·`X-Frame-Options` 등 보안 헤더, 인메모리 IP별 Rate Limiter, ZIP 슬립 방지(`_safe_zip_name`), 작업 캐시 TTL(2시간)·상한(100건) 관리.

### 3. 서버 자동 검수 & 원클릭 납품 규격 자동 보정
- **서버 자동 검수 (`POST /api/validate`, `emoticon/validator.py`)**: 업로드한 이모티콘 세트를 `specs.py` 기준 6개 항목(PNG 포맷·캔버스 픽셀 크기·파일 용량 상한·RGBA 투명 배경·72dpi 메타데이터·안전 여백) + 권장 세트 개수로 자동 검증해 `pass`/`warn`/`fail` 리포트 반환.
- **1클릭 납품 규격 자동 보정 (`POST /api/optimize`, `emoticon/optimizer.py`)**:
  - 알파 바운딩 박스 트림 → `padding_ratio` 여백을 둔 비율 유지 LANCZOS 리사이즈 → 투명 RGBA 캔버스 중앙 배치
  - 용량 상한(`max_bytes`) 초과 시 **알파 보존 PNG 팔레트 양자화(`FASTOCTREE`, 256 → 128 → 64색)** 또는 **WebP 품질 이진 탐색(90 → 40)**으로 규격 내 최고 화질 자동 선택
  - 이미지 바이너리(응답 헤더 `X-Optimize-Actions`, `X-Size-KB`, `X-Within-Limit`, `X-Dimensions`) 또는 JSON(`response_mode=json`) 반환 지원

### 4. 크리에이터 UX & 신규 비주얼 도구
- **생산성 워크플로**: `Ctrl+V` 클립보드 붙여넣기 즉시 업로드/처리, 드래그 앤 드롭 순서 변경, 원본 vs 배경 제거 **Before/After 비교 슬라이더**, `localStorage` 기반 **`📂 내 작업`** 히스토리 패널, 검수 완료 세트 **원클릭 ZIP 패키징**(대표 `main.png`·탭 `tab.png` 자동 파생).
- **움직이는 이모티콘 실시간 캔버스 프리뷰 (`POST /api/animate`)**: HTML5 캔버스에서 6종 모션(`bounce`/`shake`/`pulse`/`spin`/`wobble`/`fade`), **FPS(4–20)**, 반복 모드(**무한 반복 / 1회 재생 / 왕복 pingpong**)를 재생·일시정지·프레임 카운터와 함께 실시간 확인한 뒤 애니메이션 WebP로 저장.
- **그리드 시트 분리 오버레이**: 시트 컷 도구에서 `rows×cols` 분할선을 이미지 위에 시각적 그리드 오버레이로 실시간 미리보기 (`2×2`·`3×3`·`4×4`·`4×6` 프리셋 및 투명 거터 자동 감지 지원).
- **상단 고정(Sticky) 다크/라이트 카톡 말풍선 미리보기**: 검수 화면에서 라이트 카톡·다크 카톡·투명(체커) 배경과 채팅 배경색을 즉시 전환해 흰 테두리 잔상(White Halo)과 가독성 확인.
- **PWA & 부가 기능**: 서비스워커(`sw.js`) 오프라인 지원, 제작 가이드·예상 수익 시뮬레이터·약관·개인정보처리방침·문의(`data/feedback.jsonl`).

---

## 지원 규격 (`emoticon/specs.py` — 단일 소스)

| 플랫폼 (`key`) | 개수 | 캔버스 | 부가 규격 |
|---|---:|---|---|
| 네이버 OGQ 스티커 (`naver_ogq`) | 24 | 740×640 | 대표 240×240 · 탭 96×74 · ≤1MB/장 |
| 카카오톡 멈춰있는 (`kakao_static`) | 32 | 360×360 | 아이콘 78×78 · ≤150KB/장 |
| 카카오톡 움직이는 (`kakao_animated`) | 24 | 360×360 | 아이콘 78×78 · 정지 프레임 맞춤용(용량 상한 공식 미확정) |
| 카카오 미니 멈춰있는 (`mini_static`) | 42 | 180×180 | ≤100KB/장 |
| 카카오톡 큰 이모티콘 (`kakao_big`) | 16 | 540×540 | 아이콘 78×78 · ≤1MB/장 |
| 텔레그램 스티커 (`telegram`) | 8 | 512×512 | ≤512KB/장 |
| 슬랙 이모지 (`slack`) | 12 | 128×128 | ≤128KB/장 |
| 라인 스티커 (`line_sticker`) | 24 | 370×320 | 메인 240×240 · 탭 96×74 · ≤1MB/장 |
| 라인 이모티콘 (`line_emoji`) | 24 | 180×180 | 탭 96×74 · ≤1MB/장 |
| 미리캔버스·캔바 (`canva`) | 24 | 1080×1080 | 범용 고해상 투명 PNG |

> ⚠️ 플랫폼 정책은 수시로 변경될 수 있으므로 최종 제출 전 각 플랫폼 공식 가이드를 확인하세요. 규격 변경 시 `emoticon/specs.py` 한 곳만 수정하면 전체 코드에 반영됩니다.

---

## 주요 API 엔드포인트

| Method | Path | 설명 |
|---|---|---|
| `GET` | `/health` | 서비스 헬스체크 (플랫폼 수·활성 작업 수 반환, Rate Limit 제외) |
| `GET` | `/api/specs`, `/api/themes`, `/api/motions`, `/api/personas`, `/api/situations` | 규격·테마·모션·페르소나·상황 메타데이터 조회 |
| `POST` | `/api/analyze-sketch` | 스케치 이미지 분석(Gemini 비전) → 캐릭터 DNA + 프롬프트 팩 + 규격표 |
| `POST` | `/api/prompts` | 편집된 캐릭터·상황·화풍·소품으로 프롬프트 재생성 (무비용) |
| `POST` | `/api/image-prompt` | 주제 + 17종 예술 화풍 단일 이미지 프롬프트 조립 |
| `POST` | `/api/process-images` | 개별/시트(`mode=sheet`, `rows`/`cols`) 업로드 → 배경제거·규격변환·흰 테두리 처리 |
| `POST` | `/api/validate` | 플랫폼 규격(`specs.py`) 기반 다중 이미지 자동 검수 리포트 |
| `POST` | `/api/optimize` | 1클릭 납품 규격 자동 보정 (비율 유지 리사이즈·패딩·PNG 양자화/WebP 이진 탐색) |
| `POST` | `/api/animate` | 정적 이미지 → 모션·FPS(4–20)·loop·pingpong 애니메이션 WebP 생성 |
| `GET` | `/api/download-zip` | 처리 완료 세트 ZIP 다운로드 (`main.png`·`tab.png` 자동 포함) |
| `POST` | `/api/toon/story`, `/api/toon/compose` | 인스타툰 컷 분할(Gemini) 및 캐러셀 슬라이드 합성 |
| `POST` | `/api/feedback` | 문의·피드백 접수 (`data/feedback.jsonl`) |
| `GET` | `/api/admin/stats`, `/api/admin/feedback` | 운영 통계·문의 조회 (`ADMIN_KEY` 인증 필요) |

---

## 로컬 실행

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt        # 기본 의존성 (FastAPI, Pillow, google-genai 등)
.venv/bin/pip install -r requirements-dev.txt    # (선택) 개발/테스트 도구 (pytest, httpx, ruff)
.venv/bin/pip install -r requirements-rembg.txt  # (선택) 복잡한 배경 AI 제거(rembg)
cp .env.example .env                             # GOOGLE_API_KEY 입력 (aistudio.google.com/app/apikey, 무료)
.venv/bin/uvicorn backend.main:app --reload      # → http://localhost:8000
```

### 환경변수

| 변수 | 필수 | 용도 |
|---|---|---|
| `GOOGLE_API_KEY` | ✅ | 스케치 분석·인스타툰 컷 분할 (무료 Gemini 비전/텍스트). |
| `GENERATION_PROVIDER` | — | 기본값 `prompt_export` (Render 배포 시 `render.yaml`에 고정). |
| `ADMIN_KEY` | — | 운영 대시보드(`/api/admin/*`) 인증 (`X-Admin-Key` 헤더 또는 `key` 쿼리). 미설정 시 비활성. |
| `SITE_URL` | — | 배포 도메인 (`robots.txt`·`sitemap.xml` 절대경로 생성). |
| `SENTRY_DSN` | — | 에러 모니터링 (`sentry-sdk` 설치 시에만 활성화). |

---

## 테스트 및 품질 검증

### Pytest & Ruff (CI 동일 기준)

```bash
.venv/bin/ruff check .   # 린트 (0 errors)
.venv/bin/pytest -q      # 단위·API 통합 테스트 (94 passed)
```

GitHub Actions(`.github/workflows/ci.yml`)가 `main` / `feat/**` 푸시 및 PR마다 Python 3.11 환경에서 `ruff check .`와 `pytest -q`를 자동 실행합니다.

### 모듈 자체검증 (무API)

```bash
.venv/bin/python -m emoticon.specs      # 규격 레지스트리 무결성
.venv/bin/python -m emoticon.generate   # 프롬프트 조립 + 전처리
.venv/bin/python -m emoticon.images     # 리사이즈/알파/외곽선/시트분리/애니메이션/캐러셀/ZIP
```

---

## 배포 (Render Free — `$0/mo`)

`render.yaml` 블루프린트로 Render 무료 웹 서비스에 바로 배포할 수 있습니다:

- **런타임**: Python `3.11.11`
- **빌드/실행**: `pip install -r requirements.txt` → `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
- **헬스체크**: `/health`
- **라이브 배포**: https://emoticon-studio-ieqs.onrender.com

---

## 프로젝트 구조

```
.github/workflows/ci.yml  GitHub Actions CI (Python 3.11 · ruff · pytest)
render.yaml               Render Free ($0/mo) 배포 블루프린트
backend/
  main.py                 FastAPI 백엔드: 분석/프롬프트/변환/검수/보정/애니메이션/인스타툰/운영 + 보안 헤더·Rate Limit·PWA
emoticon/
  specs.py                10개 플랫폼 규격 레지스트리 (단일 소스 오브 트루스)
  validator.py            플랫폼 규격 자동 검수기 (6항목 + 세트 개수 Pass/Warn/Fail)
  optimizer.py            1클릭 납품 규격 자동 보정기 (리사이즈·패딩·PNG 양자화·WebP 품질 이진 탐색)
  images.py               순수 Pillow 배경제거/40M px 폭탄 방지/트림/리사이즈/외곽선/시트분리/WebP 모션/캐러셀/ZIP
  generate.py             스케치→캐릭터 DNA(비전) + N개 프롬프트 + 17종 예술 화풍 + 택소노미
  gemini_client.py        무료 Gemini 호출 (모델 폴백 + 키 이중화)
  toon.py                 인스타툰 스토리보드(컷 분할 + 컷별 프롬프트)
frontend/                 프레임워크 없는 위저드 SPA (index.html · css/style.css · js/app.js · PWA)
tests/                    pytest 94개 테스트 스위트 (API · 규격 · 검수 · 보정 · 이미지 · 프롬프트/인스타툰)
```

> 문의 접수는 `data/feedback.jsonl`에 저장됩니다 (`.gitignore` 대상, PII 포함 가능).

---

## 향후 확장

- **Gemini 이미지 자동생성**: `generate.py`의 `_PROVIDERS`에 함수 1개 추가 + `GENERATION_PROVIDER` 전환 (유료 결제 연동 시).
- 카카오 큰/움직이는 **WebP 애니메이션 최종 납품** 고도화.
- 로그인·클라우드 프로젝트 동기화 및 다국어(i18n).
