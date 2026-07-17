# 이모티콘 스튜디오 (Emoticon Studio)

스케치 한 장을 올리면 플랫폼 규격에 맞춘 이모티콘 세트를 **개별 PNG/ZIP**으로 만들어주는 무료 자동화 툴.

돈이 드는 건 "픽셀 생성" 한 단계뿐이라(Gemini·GPT 이미지 생성 API는 무료 티어 없음),
v1은 **프롬프트 내보내기** 방식으로 완전 무료로 동작한다:

1. 스케치 업로드 + 플랫폼 선택
2. 서버가 스케치를 **무료 Gemini 비전**으로 분석 → 캐릭터 DNA + N개 프롬프트 + 규격표 생성
3. 사용자가 프롬프트를 **무료 ChatGPT/Gemini 웹**에 붙여넣어 이미지 생성 (일관성 가이드 제공)
4. 생성 이미지 업로드(개별 or **그리드 시트 자동 분리**) → 배경제거·규격변환·흰 테두리·개별 PNG
5. 검토(배경 토글·경고) 후 **ZIP 다운로드**(OGQ는 대표/탭·제출 체크리스트 자동 포함)

## 지원 규격 (`emoticon/specs.py` — 단일 소스)

| 플랫폼 | 개수 | 캔버스 | 부가 |
|---|---|---|---|
| 네이버 OGQ 스티커 | 24 | 740×640 | 대표 240×240 · 탭 96×74 · ≤1MB/장 |
| 카카오톡 (멈춰있는) | 32 | 360×360 | — |
| 카카오 미니 | 42 | 180×180 | — |

> ⚠️ 규격은 출시 전 각 플랫폼 공식 가이드에서 최종 확인. 수정은 `specs.py` 한 곳만 고치면 됨.

## 실행

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt        # 기본
.venv/bin/pip install -r requirements-rembg.txt  # (선택) 자동 배경제거
cp .env.example .env    # GOOGLE_API_KEY 입력 (aistudio.google.com/app/apikey, 무료)
.venv/bin/uvicorn backend.main:app --reload      # → http://localhost:8000
```

`GOOGLE_API_KEY` 는 스케치 분석(무료 텍스트/비전 모델)에만 쓰인다. 이미지 생성은 사용자가 무료 웹에서 직접.

## 검증 (자체검증, 무API)

```bash
.venv/bin/python -m emoticon.specs      # 규격 무결성
.venv/bin/python -m emoticon.generate   # 프롬프트 조립 + 전처리
.venv/bin/python -m emoticon.images     # 리사이즈/알파/dpi/외곽선/시트분리/ZIP
```

## 구조

```
backend/main.py   FastAPI: 분석/프롬프트/변환/ZIP + 정적 서빙 + rate limit
emoticon/
  specs.py        플랫폼 규격 레지스트리 (유일한 캘리브레이션 노브)
  gemini_client.py 무료 Gemini 호출 (모델 폴백 + 키 이중화) — beauty_ai 에서 복사
  generate.py     스케치→캐릭터 DNA(비전) + 캐릭터→N 프롬프트 + 택소노미 + 생성 프로바이더 심
  images.py       배경제거/트림/리사이즈+패딩/외곽선/시트분리/ZIP (Pillow)
frontend/         프레임워크 없는 위저드 UI (index.html + css + js)
```

## 향후 확장 (v1 제외)

- **Gemini 자동생성**: `generate.py` 의 `_PROVIDERS` 에 함수 1개 추가 + `GENERATION_PROVIDER` 변경 (결제 등록 시).
- 움직이는(WEBP/GIF)·카톡 큰(540)·라인(370×320) 규격: `specs.py` 항목 추가.
- 미리캔버스 등 범용 캐릭터: 자유 규격 항목 + 자유 프롬프트.
- 드래그 재정렬, 카톡 채팅 미리보기, 로그인·결제.
