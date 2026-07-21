"""Emoticon Studio — FastAPI Backend (무료 프롬프트-내보내기)."""

import base64
import io
import json
import sys
import time
import uuid
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from emoticon.generate import STYLE_LABELS, THEME_LABELS, generate_prompt_pack, personas_for, sample_situations
from emoticon.images import build_zip, process, process_original, split_sheet
from emoticon.specs import PLATFORMS, get_spec

app = FastAPI(title="Emoticon Studio API")

ALLOWED_ORIGINS = [
    "https://emoticon-studio.onrender.com",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "HEAD", "OPTIONS"],
    allow_headers=["Content-Type"],
)

_VALID_IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
_MAX_UPLOAD = 10 * 1024 * 1024  # 10MB/장


# --- Rate Limiter (in-memory, per-IP) — beauty_ai 에서 복사 --------------------
class RateLimiter:
    def __init__(self):
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._last_cleanup = time.time()

    def is_allowed(self, key: str, max_requests: int, window_seconds: int) -> bool:
        now = time.time()
        if now - self._last_cleanup > 300:
            cutoff = now - window_seconds
            for k in [k for k, v in self._hits.items() if not v or v[-1] < cutoff]:
                del self._hits[k]
            self._last_cleanup = now
        cutoff = now - window_seconds
        self._hits[key] = [t for t in self._hits[key] if t > cutoff]
        if len(self._hits[key]) >= max_requests:
            return False
        self._hits[key].append(now)
        return True


_limiter = RateLimiter()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _rate_limit(request: Request, endpoint: str, max_requests: int, window: int = 60):
    if not _limiter.is_allowed(f"{_client_ip(request)}:{endpoint}", max_requests, window):
        raise HTTPException(429, "요청이 너무 많습니다. 잠시 후 다시 시도해주세요.")


def _ai_error(e: Exception) -> HTTPException:
    msg = str(e)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return HTTPException(429, "AI 무료 사용량을 초과했습니다. 잠시 후 다시 시도해주세요.")
    if "503" in msg or "UNAVAILABLE" in msg:
        return HTTPException(503, "AI 서버가 일시적으로 과부하 상태입니다. 잠시 후 다시 시도해주세요.")
    return HTTPException(500, "처리 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요.")


# --- 처리된 PNG 세트 보관 (in-메모리, TTL) ------------------------------------
# {job_id: {"platform": key, "files": {filename: bytes}, "main_slot": int, "ts": float}}
_JOBS: dict[str, dict] = {}
_JOB_TTL = 2 * 60 * 60  # 2시간


def _purge_jobs():
    now = time.time()
    for jid in [j for j, v in _JOBS.items() if now - v["ts"] > _JOB_TTL]:
        del _JOBS[jid]


# --- 정적 프론트 --------------------------------------------------------------
FRONTEND = ROOT / "frontend"
app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


@app.head("/")
async def head_index():
    return HTMLResponse("")


@app.get("/")
async def index():
    return FileResponse(str(FRONTEND / "index.html"))


@app.get("/api/specs")
async def specs_ep():
    """검수 도구가 규격을 단일 소스(specs.py)에서 읽도록 노출."""
    return {k: {"label": s.label, "count": s.count, "w": s.canvas[0], "h": s.canvas[1],
                "dpi": s.dpi, "max_bytes": s.max_bytes} for k, s in PLATFORMS.items()}


@app.get("/api/themes")
async def themes_ep():
    """테마 칩 목록 (key → 한국어 라벨)."""
    return THEME_LABELS


@app.get("/api/styles")
async def styles_ep():
    """화풍(아트 스타일) 프리셋 목록 (key → 한국어 라벨)."""
    return STYLE_LABELS


@app.get("/api/personas")
async def personas_ep(theme: str = "basic"):
    """대테마의 중테마(타겟 페르소나) 목록."""
    return {"theme": theme, "personas": personas_for(theme)}


@app.get("/api/situations")
async def situations_ep(theme: str = "basic", count: int = 24, persona: str = ""):
    """테마(+페르소나) 풀에서 count 개 무작위 샘플. 여러 번 호출하면 매번 다른 조합."""
    count = max(1, min(count, 100))
    return {"theme": theme, "persona": persona, "situations": sample_situations(theme, count, persona)}


# --- 1) 스케치 분석 → 캐릭터 + 프롬프트 + 규격표 ------------------------------
@app.post("/api/analyze-sketch")
async def analyze_sketch_ep(request: Request, file: UploadFile = File(...), platform: str = Form(...), style: str = Form("")):
    _rate_limit(request, "analyze", max_requests=10)
    spec = _spec_or_400(platform)
    if file.content_type not in _VALID_IMAGE_TYPES:
        raise HTTPException(400, "지원하지 않는 이미지 형식입니다. (JPEG/PNG/WEBP)")
    contents = await file.read()
    if len(contents) > _MAX_UPLOAD:
        raise HTTPException(400, "파일 크기가 10MB를 초과합니다.")
    try:
        image = Image.open(io.BytesIO(contents))
        return generate_prompt_pack(spec, sketch=image, style=style)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise _ai_error(e)


# --- 2) 편집된 캐릭터로 프롬프트 재생성 (비전 재호출 없음, 무비용) -----------
@app.post("/api/prompts")
async def prompts_ep(request: Request, data: dict):
    _rate_limit(request, "prompts", max_requests=30)
    spec = _spec_or_400(data.get("platform", ""))
    character = data.get("character")
    if not isinstance(character, dict) or not character:
        raise HTTPException(400, "character 정보가 필요합니다.")
    situations = data.get("situations")  # 유저 입력 상황 목록(선택). 없으면 기본 택소노미.
    if situations is not None and not isinstance(situations, list):
        raise HTTPException(400, "situations 는 문자열 목록이어야 합니다.")
    style = data.get("style", "") if isinstance(data.get("style", ""), str) else ""
    props = data.get("props")
    if not isinstance(props, list):
        props = None
    try:
        return generate_prompt_pack(spec, character=character, situations=situations or None,
                                    style=style, props=props or None)
    except ValueError as e:
        raise HTTPException(422, str(e))


# --- 3) 생성 이미지 업로드 → 규격 PNG 처리 (job 보관) ------------------------
@app.post("/api/process-images")
async def process_images_ep(
    request: Request,
    platform: str = Form(...),
    files: list[UploadFile] = File(...),
    job_id: str = Form(""),
    slots: str = Form(""),
    main_slot: int = Form(0),
    remove_bg: str = Form("auto"),
    outline_px: int = Form(0),
    mode: str = Form("individual"),   # "individual" | "sheet"
    rows: int = Form(0),
    cols: int = Form(0),
):
    _rate_limit(request, "process", max_requests=20)
    is_original = platform == "original"   # 리사이즈 없이 원본 크기 가공(배경제거/흰테두리 도구)
    spec = None if is_original else _spec_or_400(platform)
    cap = 60 if spec is None else spec.count
    if remove_bg not in ("auto", "on", "off"):
        remove_bg = "auto"
    outline_px = max(0, min(int(outline_px), 40))

    _purge_jobs()
    job = _JOBS.get(job_id) if job_id else None
    if job is None:
        job_id = uuid.uuid4().hex
        job = {"platform": platform, "files": {}, "main_slot": main_slot, "ts": time.time()}
        _JOBS[job_id] = job
    elif job["platform"] != platform:
        raise HTTPException(400, "job 의 플랫폼이 요청과 다릅니다.")
    job["main_slot"] = main_slot
    job["ts"] = time.time()

    # (raw_bytes, slot) 목록 구성
    jobs_in: list[tuple[bytes, int]] = []
    if mode == "sheet":
        base = len(job["files"])  # 여러 시트 업로드 시 이어서 번호
        for f in files:
            if f.content_type not in _VALID_IMAGE_TYPES:
                raise HTTPException(400, f"지원하지 않는 형식: {f.filename}")
            raw = await f.read()
            if len(raw) > _MAX_UPLOAD:
                raise HTTPException(400, f"파일 크기 초과(10MB): {f.filename}")
            try:
                cells = split_sheet(raw, rows or None, cols or None)
            except ValueError as e:
                raise HTTPException(422, str(e))
            for cell in cells:
                if base + len(jobs_in) >= cap:
                    break
                jobs_in.append((cell, base + len(jobs_in)))
        if not jobs_in:
            raise HTTPException(422, "시트에서 이모티콘을 찾지 못했습니다. 투명 배경/그리드를 확인하거나 행·열을 지정하세요.")
    else:
        if len(files) > cap + 5:
            raise HTTPException(400, f"한 번에 최대 {cap}장까지입니다.")
        try:
            slot_list = json.loads(slots) if slots else list(range(len(files)))
        except json.JSONDecodeError:
            raise HTTPException(400, "slots 형식이 올바르지 않습니다.")
        if len(slot_list) != len(files):
            raise HTTPException(400, "slots 개수가 파일 개수와 다릅니다.")
        for f, slot in zip(files, slot_list):
            if f.content_type not in _VALID_IMAGE_TYPES:
                raise HTTPException(400, f"지원하지 않는 형식: {f.filename}")
            raw = await f.read()
            if len(raw) > _MAX_UPLOAD:
                raise HTTPException(400, f"파일 크기 초과(10MB): {f.filename}")
            jobs_in.append((raw, int(slot)))

    items = []
    for raw, slot in jobs_in:
        try:
            if spec is None:
                png, filename, warns = process_original(raw, slot, remove_bg, outline_px)
                w, h = Image.open(io.BytesIO(png)).size
            else:
                png, filename, warns = process(raw, spec, slot, remove_bg, outline_px)
                w, h = spec.canvas
        except Exception:
            raise HTTPException(422, "이미지 처리에 실패했습니다.")
        job["files"][filename] = png
        items.append({
            "slot": slot,
            "filename": filename,
            "width": w,
            "height": h,
            "preview": "data:image/png;base64," + base64.b64encode(png).decode(),
            "warnings": warns,
        })

    return {"job_id": job_id, "count_done": len(job["files"]), "count_needed": cap, "items": items}


# --- 4) ZIP 다운로드 ----------------------------------------------------------
@app.get("/api/download-zip")
async def download_zip_ep(job_id: str, main_slot: int | None = None):
    _purge_jobs()
    job = _JOBS.get(job_id)
    if not job or not job["files"]:
        raise HTTPException(404, "결과를 찾을 수 없거나 만료되었습니다.")
    if job["platform"] == "original":
        zbytes = build_zip(None, job["files"])
        fname = "emoticons"
    else:
        spec = get_spec(job["platform"])
        ms = main_slot if main_slot is not None else job.get("main_slot", 0)
        main_source = job["files"].get(spec.naming.format(i=ms + 1))
        zbytes = build_zip(spec, job["files"], main_source=main_source)
        fname = spec.key
    return Response(
        content=zbytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}_emoticons.zip"'},
    )


def _spec_or_400(platform: str):
    try:
        return get_spec(platform)
    except ValueError as e:
        raise HTTPException(400, str(e))
