# 이모티콘 스튜디오 (Emoticon Studio)

스케치 한 장을 올리면 플랫폼 규격에 맞춘 이모티콘 세트를 **개별 PNG/ZIP**으로 만들어주는 무료 자동화 툴.

돈이 드는 건 "픽셀 생성" 한 단계뿐이라(Gemini·GPT 이미지 생성 API는 무료 티어 없음),
**프롬프트 내보내기** 방식으로 완전 무료로 동작한다:

1. 스케치 업로드 + 플랫폼 선택 + (선택) 화풍·의상 소품
2. 서버가 스케치를 **무료 Gemini 비전**으로 분석 → 캐릭터 DNA + N개 프롬프트 + 규격표 생성
3. 사용자가 프롬프트를 **무료 ChatGPT/Gemini 웹**에 붙여넣어 이미지 생성 (일관성 가이드 제공)
4. 생성 이미지 업로드(개별 or **그리드 시트 자동 분리**) → 배경제거·규격변환·흰 테두리·개별 PNG
5. **검수 페이지**(메신저 미리보기·자동 점검·제출 체크리스트)에서 확인 후 **ZIP 다운로드**

## 화면·기능

- **스케치로 세트 만들기** — 위 메인 플로우. 화풍 예시카드(귀여운/두꺼운/미니멀/플랫/픽셀/애니풍/크레용/레트로)·의상 소품 지정.
- **인스타툰 만들기** — 이야기 → 무료 Gemini로 컷 분할 + 컷별 프롬프트 → 업로드 컷을 4:5(또는 1:1) 캐러셀 슬라이드로 합성(말풍선 자리 가이드·1컷/4컷 레이아웃).
- **이미지 만들기** — 주제 + 예술 화풍(17종) → 무료 웹에 붙여넣을 단일 이미지 프롬프트(API 미사용, 순수 조립).
- **도구** — 시트 분리 / 배경 제거(단색 배경은 텍스트 보존 flood-fill, 복잡한 배경은 rembg) / 흰 테두리 / 규격 변환 / **움직이는 변환**(모션 프리셋 → 반복 WebP).
- **검수** — 클라이언트 캔버스 점검(대표색·중복 의심·미채색·규격) + iPhone풍 메신저 미리보기 + 통합 제출 체크리스트.
- **정보** — 제작 가이드(플랫폼별 링크)·예상 수익 시뮬레이터·약관·개인정보처리방침·문의.
- **PWA** — 설치·오프라인(서비스워커 stale-while-revalidate) 지원.

## 지원 규격 (`emoticon/specs.py` — 단일 소스)

| 플랫폼 | 개수 | 캔버스 | 부가 |
|---|---|---|---|
| 네이버 OGQ 스티커 | 24 | 740×640 | 대표 240×240 · 탭 96×74 · ≤1MB/장 |
| 카카오톡 (멈춰있는) | 32 | 360×360 | 아이콘 78×78 · ≤150KB/장 |
| 카카오톡 (움직이는) | 24 | 360×360 | 아이콘 78×78 · 정지 프레임 맞춤용(용량 상한 공식 미확정) |
| 카카오 미니 (멈춰있는) | 42 | 180×180 | ≤100KB/장 |
| 카카오톡 큰 이모티콘 | 16 | 540×540 | 아이콘 78×78 · ≤1MB/장 |
| 텔레그램 스티커 | 8 | 512×512 | ≤512KB/장 |
| 슬랙 이모지 | 12 | 128×128 | ≤128KB/장 |
| 라인 스티커 | 24 | 370×320 | 메인 240×240 · 탭 96×74 · ≤1MB/장 |
| 라인 이모티콘 | 24 | 180×180 | 탭 96×74 · ≤1MB/장 |
| 미리캔버스·캔바 | 24 | 1080×1080 | 범용 고해상 소스 |

> ⚠️ 규격은 출시 전 각 플랫폼 공식 가이드에서 최종 확인. 수정은 `specs.py` 한 곳만 고치면 코드 전체에 전파.

## 실행

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt        # 기본
.venv/bin/pip install -r requirements-rembg.txt  # (선택) 복잡한 배경 자동제거(rembg)
cp .env.example .env    # GOOGLE_API_KEY 입력 (aistudio.google.com/app/apikey, 무료)
.venv/bin/uvicorn backend.main:app --reload      # → http://localhost:8000
```

**환경변수**

| 변수 | 필수 | 용도 |
|---|---|---|
| `GOOGLE_API_KEY` | ✅ | 스케치 분석·인스타툰 컷 분할(무료 Gemini 비전/텍스트). 이미지 생성은 사용자가 무료 웹에서 직접. |
| `ADMIN_KEY` | — | 운영 대시보드(`/api/admin/*`) 인증. 없으면 대시보드 비활성. |
| `SITE_URL` | — | 배포 도메인(robots.txt·sitemap.xml 절대경로). |
| `SENTRY_DSN` | — | 에러 모니터링(sentry-sdk 설치 시에만). |

## 검증 (자체검증, 무API)

```bash
.venv/bin/python -m emoticon.specs      # 규격 무결성
.venv/bin/python -m emoticon.generate   # 프롬프트 조립 + 전처리
.venv/bin/python -m emoticon.images     # 리사이즈/알파/외곽선/시트분리/애니메이션/캐러셀/ZIP
```

## 구조

```
backend/main.py    FastAPI: 분석/프롬프트/변환/애니메이션/인스타툰/피드백/운영 + 정적 서빙
                   + 보안 헤더·rate limit·404/robots/sitemap·PWA 라우트
emoticon/
  specs.py         플랫폼 규격 레지스트리 (유일한 캘리브레이션 노브)
  gemini_client.py 무료 Gemini 호출 (모델 폴백 + 키 이중화) — beauty_ai 에서 복사
  generate.py      스케치→캐릭터 DNA(비전) + 캐릭터→N 프롬프트 + 화풍/택소노미 + 이미지 프롬프트
  images.py        배경제거/트림/리사이즈+패딩/외곽선/시트분리/애니메이션(WebP)/캐러셀/ZIP (Pillow)
  toon.py          인스타툰: 이야기→컷 분할 + 컷별 프롬프트(스토리보드)
frontend/          프레임워크 없는 위저드 UI (index.html + css + js)
                   + manifest.webmanifest · sw.js (PWA)
```

배포: `render.yaml`(Render) + `requirements.txt`. 문의 접수는 `data/feedback.jsonl`(gitignore, PII 가능).

## 향후 확장

- **Gemini 자동생성**: `generate.py` 의 `_PROVIDERS` 에 함수 1개 추가 + `GENERATION_PROVIDER` 변경 (결제 등록 시).
- 카카오 큰/움직이는 **WebP 애니메이션 최종 납품**(현재는 정지 프레임 규격 맞춤 + 도구의 모션 변환까지).
- 드래그 재정렬 고도화, 로그인·결제, 다국어(i18n).
