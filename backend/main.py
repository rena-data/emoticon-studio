"""Emoticon Studio — FastAPI Backend (무료 프롬프트-내보내기)."""

import asyncio
import base64
import hmac
import io
import json
import logging
import os
import re
import sys
import time
import uuid
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from emoticon.generate import (  # noqa: E402
    THEME_LABELS,
    build_image_prompt,
    generate_prompt_pack,
    personas_for,
    sample_situations,
)
from emoticon.image_provider import DEFAULT_PREVIEW_SIZE, generate_pack_preview  # noqa: E402
from emoticon.images import (  # noqa: E402
    MOTIONS,
    InvalidImageError,
    animate,
    build_zip,
    compose_carousel,
    open_image,
    process,
    process_original,
    split_sheet,
)
from emoticon.monetization import (  # noqa: E402
    CouponAlreadyRedeemedError,
    InsufficientCreditsError,
    InvalidCouponError,
    InvalidPlanError,
    get_credit_ledger_store,
    get_pricing_catalog,
    is_live_pg_configured,
)
from emoticon.optimizer import optimize_for_platform  # noqa: E402
from emoticon.qa_reviewer import generate_approval_readiness_report, review_pack  # noqa: E402
from emoticon.specs import PLATFORMS, get_spec  # noqa: E402
from emoticon.toon import MAX_PANELS, storyboard  # noqa: E402
from emoticon.validator import validate_pack  # noqa: E402
from emoticon.workspace_store import get_workspace_store  # noqa: E402

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("emoticon_studio")

app = FastAPI(title="Emoticon Studio API")

ALLOWED_ORIGINS = [
    "https://emoticon-studio.onrender.com",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "HEAD", "OPTIONS"],
    allow_headers=["Content-Type"],
    expose_headers=["X-Optimize-Actions", "X-Size-KB", "X-Within-Limit", "X-Dimensions"],
)

# 에러 모니터링(선택): SENTRY_DSN 환경변수가 있고 sentry-sdk가 설치돼 있을 때만 활성화
if os.getenv("SENTRY_DSN"):
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=os.getenv("SENTRY_DSN"), traces_sample_rate=0.0)
    except Exception:
        pass  # 미설치/실패해도 서비스는 정상 동작


# 보안 헤더 — 모든 응답에 부착. CSP는 앱이 쓰는 blob:(검수·미리보기)·data:(썸네일) 허용.
_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "     # 인라인 테마 초기화 스크립트(FOUC 방지) 때문에 unsafe-inline 유지
    "style-src 'self' 'unsafe-inline'; "      # 일부 인라인 style 속성
    "img-src 'self' data: blob:; "            # 썸네일(data:)·검수/미리보기(blob:)
    "connect-src 'self'; font-src 'self'; worker-src 'self'; "
    "object-src 'none'; base-uri 'self'; frame-ancestors 'self'"
)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")  # HTTPS에서만 적용됨
    resp.headers.setdefault("Content-Security-Policy", _CSP)
    return resp

_VALID_IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
_MAX_UPLOAD = 10 * 1024 * 1024  # 10MB/장


# --- Rate Limiter (in-memory, per-IP) -----------------------------------------
class RateLimiter:
    def __init__(self):
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._max_window: int = 300
        self._last_cleanup = time.monotonic()

    def is_allowed(self, key: str, max_requests: int, window_seconds: int) -> bool:
        now = time.monotonic()
        if window_seconds > self._max_window:
            self._max_window = window_seconds
        if now - self._last_cleanup > 300:
            global_cutoff = now - self._max_window
            for k in [k for k, v in self._hits.items() if not v or v[-1] < global_cutoff]:
                del self._hits[k]
            self._last_cleanup = now
        cutoff = now - window_seconds
        self._hits[key] = [t for t in self._hits[key] if t > cutoff]
        if len(self._hits[key]) >= max_requests:
            return False
        self._hits[key].append(now)
        return True

    def reset(self) -> None:
        self._hits.clear()
        self._last_cleanup = time.monotonic()


_limiter = RateLimiter()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


_USAGE: dict[str, int] = defaultdict(int)  # 엔드포인트별 누적 호출 수(운영 대시보드용, 서버 재시작 시 초기화)


def _rate_limit(request: Request, endpoint: str, max_requests: int, window: int = 60):
    _USAGE[endpoint] += 1
    if not _limiter.is_allowed(f"{_client_ip(request)}:{endpoint}", max_requests, window):
        logger.warning("rate_limit_exceeded endpoint=%s ip=%s", endpoint, _client_ip(request))
        raise HTTPException(429, "요청이 너무 많습니다. 잠시 후 다시 시도해주세요.")


async def _read_image(f: UploadFile, name: str | None = "") -> bytes:
    """업로드 이미지 검증(형식·빈파일·용량) 후 bytes 반환."""
    tag = f": {name}" if name else ""
    if f.content_type not in _VALID_IMAGE_TYPES:
        raise HTTPException(400, f"지원하지 않는 이미지 형식입니다. (JPEG/PNG/WEBP){tag}")
    raw = await f.read()
    if not raw:
        raise HTTPException(400, f"빈 이미지 파일입니다{tag}.")
    if len(raw) > _MAX_UPLOAD:
        raise HTTPException(400, f"파일 크기가 {_MAX_UPLOAD // (1024 * 1024)}MB를 초과합니다{tag}.")
    return raw


def _ai_error(e: Exception) -> HTTPException:
    logger.error("ai_call_failed error=%s", e)
    msg = str(e)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return HTTPException(429, "AI 무료 사용량을 초과했습니다. 잠시 후 다시 시도해주세요.")
    if "503" in msg or "UNAVAILABLE" in msg:
        return HTTPException(503, "AI 서버가 일시적으로 과부하 상태입니다. 잠시 후 다시 시도해주세요.")
    return HTTPException(500, "처리 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요.")


# --- 처리된 PNG 세트 보관 (in-메모리, TTL + 최대 개수 상한) --------------------
# {job_id: {"platform": key, "files": {filename: bytes}, "main_slot": int, "ts": float}}
_JOBS: dict[str, dict] = {}
_JOB_TTL = 2 * 60 * 60  # 2시간
_MAX_JOBS = 100


def _purge_expired_jobs():
    now = time.time()
    for jid in [j for j, v in _JOBS.items() if now - v["ts"] > _JOB_TTL]:
        del _JOBS[jid]


def _reserve_job_slot():
    """신규 job 삽입 직전 호출: 만료된 job 정리 후 상한(_MAX_JOBS)에 도달하면 가장 오래된 job 제거."""
    _purge_expired_jobs()
    if len(_JOBS) >= _MAX_JOBS:
        oldest = sorted(_JOBS.items(), key=lambda kv: kv[1]["ts"])
        for jid, _ in oldest[: len(_JOBS) - _MAX_JOBS + 1]:
            del _JOBS[jid]


# --- 정적 프론트 --------------------------------------------------------------
FRONTEND = ROOT / "frontend"
_FEEDBACK_FILE = ROOT / "data" / "feedback.jsonl"  # ⚠️ 이용자 문의(PII 가능) — gitignore 필수
app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


@app.head("/")
async def head_index():
    return HTMLResponse("")


@app.get("/")
async def index():
    return FileResponse(str(FRONTEND / "index.html"))


@app.get("/sw.js")
async def service_worker():  # 루트 스코프로 서비스워커 제공(PWA 오프라인)
    return FileResponse(str(FRONTEND / "sw.js"), media_type="application/javascript")


@app.get("/robots.txt")
async def robots():
    base = os.getenv("SITE_URL", "").rstrip("/")
    sitemap = f"{base}/sitemap.xml" if base else "/sitemap.xml"
    return Response(f"User-agent: *\nAllow: /\nSitemap: {sitemap}\n", media_type="text/plain")


@app.get("/sitemap.xml")
async def sitemap():
    base = os.getenv("SITE_URL", "").rstrip("/")  # 배포 시 SITE_URL=https://도메인 설정 권장
    loc = f"{base}/" if base else "/"
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           f"<url><loc>{loc}</loc></url></urlset>")
    return Response(xml, media_type="application/xml")


_404_HTML = (
    "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<title>404 · 이모티콘 스튜디오</title>"
    "<style>body{font-family:system-ui,'Apple SD Gothic Neo',sans-serif;background:#fafbfc;color:#1a1d24;"
    "display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0;text-align:center}"
    ".b{padding:32px}h1{font-size:3rem;margin:0}p{color:#666}a{display:inline-block;margin-top:14px;"
    "background:#4f46e5;color:#fff;text-decoration:none;padding:10px 20px;border-radius:10px}</style></head>"
    "<body><div class='b'><h1>🔍 404</h1><p>페이지를 찾을 수 없어요.</p>"
    "<a href='/'>🏠 홈으로 돌아가기</a></div></body></html>"
)


@app.exception_handler(404)
async def not_found(request: Request, exc):
    # API·정적 경로는 JSON 404 유지, 그 외는 친절한 HTML
    if request.url.path.startswith(("/api/", "/static/")):
        return JSONResponse({"detail": getattr(exc, "detail", "Not found")}, status_code=404)
    return HTMLResponse(_404_HTML, status_code=404)


@app.get("/health")
async def health():
    """헬스체크 엔드포인트 (Render/모니터링용, 레이트 리밋 제외)."""
    _purge_expired_jobs()
    return {
        "status": "ok",
        "service": "emoticon-studio",
        "platforms": len(PLATFORMS),
        "jobs_active": len(_JOBS),
    }


@app.get("/api/specs")
async def specs_ep():
    """검수 도구가 규격을 단일 소스(specs.py)에서 읽도록 노출."""
    return {k: {"label": s.label, "count": s.count, "w": s.canvas[0], "h": s.canvas[1],
                "dpi": s.dpi, "max_bytes": s.max_bytes, "margin": s.margin,
                "main": list(s.main) if s.main else None,
                "tab": list(s.tab) if s.tab else None,
                "notes": s.notes} for k, s in PLATFORMS.items()}


@app.get("/api/themes")
async def themes_ep():
    """테마 칩 목록 (key → 한국어 라벨)."""
    return THEME_LABELS


@app.get("/api/motions")
async def motions_ep():
    """움직이는 변환 모션 프리셋 목록 (key → 한국어 라벨)."""
    return MOTIONS


@app.post("/api/validate")
async def validate_ep(
    request: Request,
    platform: str = Form(...),
    files: list[UploadFile] = File(...),
):
    """업로드된 이모티콘 PNG들을 플랫폼 규격(specs.py)에 대조해 자동 검수 리포트 반환."""
    _rate_limit(request, "validate", max_requests=30)
    spec = _spec_or_400(platform)
    if not files:
        raise HTTPException(400, "검수할 이미지를 업로드해주세요.")
    if len(files) > spec.count + 10:
        raise HTTPException(400, f"한 번에 최대 {spec.count + 10}장까지 검수할 수 있습니다.")
    items_in: list[tuple[str, bytes]] = []
    for f in files:
        raw = await _read_image(f, f.filename)
        items_in.append((f.filename or "", raw))
    try:
        return await asyncio.to_thread(validate_pack, items_in, spec)
    except InvalidImageError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/optimize")
async def optimize_ep(
    request: Request,
    file: UploadFile = File(...),
    platform: str = Form(...),
    kind: str = Form("main"),
    remove_bg: bool = Form(False),
    padding_ratio: float = Form(0.06),
    output_format: str = Form("PNG"),
    response_mode: str = Form("image"),
):
    """단일 이미지를 플랫폼 납품 규격(specs.py)에 맞게 1클릭 자동 보정한다."""
    _rate_limit(request, "optimize", max_requests=120)
    _spec_or_400(platform)
    raw = await _read_image(file, file.filename)
    try:
        result = await asyncio.to_thread(
            optimize_for_platform,
            raw,
            platform,
            kind=kind,
            remove_bg=remove_bg,
            padding_ratio=padding_ratio,
            output_format=output_format,
        )
    except (InvalidImageError, ValueError) as e:
        raise HTTPException(400, str(e)) from e

    fmt = result["format"]
    media_type = "image/webp" if fmt == "WEBP" else "image/png"
    ext = "webp" if fmt == "WEBP" else "png"

    if response_mode.lower() == "json":
        return {
            "platform": result["platform"],
            "kind": result["kind"],
            "format": fmt,
            "width": result["width"],
            "height": result["height"],
            "size_bytes": result["size_bytes"],
            "size_kb": result["size_kb"],
            "max_kb": result["max_kb"],
            "within_limit": result["within_limit"],
            "actions": result["actions"],
            "preview": f"data:{media_type};base64," + base64.b64encode(result["bytes"]).decode(),
        }

    stem = Path(file.filename or "emoticon").stem
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]", "_", stem).strip("_") or "emoticon"
    headers = {
        "X-Optimize-Actions": ", ".join(result["actions"]),
        "X-Size-KB": str(result["size_kb"]),
        "X-Within-Limit": "true" if result["within_limit"] else "false",
        "X-Dimensions": f"{result['width']}x{result['height']}",
        "Content-Disposition": f'attachment; filename="{safe_stem}_optimized.{ext}"',
    }
    return Response(content=result["bytes"], media_type=media_type, headers=headers)


@app.post("/api/animate")
async def animate_ep(
    request: Request,
    file: UploadFile = File(...),
    motion: str = Form("bounce"),
    platform: str = Form(""),
    fps: int = Form(12),
    loop: int = Form(0),
    pingpong: bool = Form(False),
):
    """정적 이미지 → 모션 프리셋 반복 애니메이션 WebP(무료·자동). 미리보기/다운로드용."""
    _rate_limit(request, "animate", max_requests=20)
    raw = await _read_image(file)
    try:
        if platform and platform != "original":
            size = _spec_or_400(platform).canvas
        else:
            img = await asyncio.to_thread(open_image, raw)
            s = min(max(img.size), 1080)
            size = (s, s)  # 원본 정사각(최대 1080)
        clamped_fps = max(4, min(fps, 20))
        clamped_loop = max(0, min(loop, 10))
        duration = round(1000 / clamped_fps)
        webp = await asyncio.to_thread(
            animate,
            raw,
            motion,
            size=size,
            frames=16,
            duration=duration,
            loop=clamped_loop,
            pingpong=pingpong,
        )
    except HTTPException:
        raise
    except InvalidImageError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        logger.warning("animate_failed error=%s", e)
        raise HTTPException(422, "애니메이션 생성에 실패했습니다.") from e
    return Response(content=webp, media_type="image/webp")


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
    contents = await _read_image(file)
    try:
        image = await asyncio.to_thread(open_image, contents)
    except InvalidImageError as e:
        raise HTTPException(400, str(e)) from e
    try:
        return await asyncio.to_thread(generate_prompt_pack, spec, sketch=image, style=style)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:
        raise _ai_error(e) from e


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
        raise HTTPException(422, str(e)) from e


# --- 이미지 만들기: 주제 + 예술 화풍 → 단일 이미지 프롬프트 ------------------
@app.post("/api/image-prompt")
async def image_prompt_ep(request: Request, data: dict):
    _rate_limit(request, "imgprompt", max_requests=60)
    subject = data.get("subject", "")
    if not isinstance(subject, str) or not subject.strip():
        raise HTTPException(400, "무엇을 그릴지 입력해주세요.")
    if len(subject) > 1000:
        raise HTTPException(400, "주제가 너무 깁니다.")
    style = data.get("style", "") if isinstance(data.get("style"), str) else ""
    details = data.get("details", "") if isinstance(data.get("details"), str) else ""
    return {"prompt": build_image_prompt(subject, style, details[:500])}


# --- 문의·피드백 (서버 파일에 append, 이메일은 선택) ------------------------
@app.post("/api/feedback")
async def feedback_ep(request: Request, data: dict):
    _rate_limit(request, "feedback", max_requests=5, window=300)  # 5분에 5건
    msg = data.get("message", "")
    if not isinstance(msg, str) or not msg.strip():
        raise HTTPException(400, "내용을 입력해주세요.")
    if len(msg) > 4000:
        raise HTTPException(400, "내용이 너무 깁니다. (4000자 이내)")
    ftype = data.get("type", "기타")
    if ftype not in ("버그", "건의", "문의", "기타"):
        ftype = "기타"
    email = data.get("email", "")
    email = email.strip() if isinstance(email, str) else ""
    if len(email) > 200:
        raise HTTPException(400, "이메일이 너무 깁니다.")
    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "type": ftype,
             "message": msg.strip(), "email": email}  # IP 등 식별정보는 저장하지 않음
    try:
        _FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
        with _FEEDBACK_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.error("feedback_write_failed error=%s", e)
        raise HTTPException(500, "접수에 실패했습니다. 잠시 후 다시 시도해주세요.") from e
    return {"ok": True}


# --- 운영자 대시보드 (ADMIN_KEY 환경변수로 보호) ----------------------------
def _require_admin(key: str, header_key: str | None = None):
    expected = os.getenv("ADMIN_KEY")
    provided = header_key or key or ""
    if not expected or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(403, "관리자 인증 실패")


@app.get("/api/admin/stats")
async def admin_stats(key: str = "", x_admin_key: str | None = Header(default=None)):
    _require_admin(key, x_admin_key)
    fb = 0
    if _FEEDBACK_FILE.exists():
        with _FEEDBACK_FILE.open(encoding="utf-8") as f:
            fb = sum(1 for _ in f)
    return {"usage": dict(_USAGE), "feedback_count": fb, "jobs_active": len(_JOBS)}


@app.get("/api/admin/feedback")
async def admin_feedback(key: str = "", limit: int = 100, x_admin_key: str | None = Header(default=None)):
    _require_admin(key, x_admin_key)
    limit = max(1, min(limit, 500))
    items = []
    if _FEEDBACK_FILE.exists():
        with _FEEDBACK_FILE.open(encoding="utf-8") as f:
            for line in f:
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return {"items": items[-limit:][::-1]}  # 최신순


# --- 인스타툰: 스토리 → 컷 분할 + 컷별 프롬프트 (무료 Gemini) ----------------
@app.post("/api/toon/story")
async def toon_story_ep(request: Request, data: dict):
    _rate_limit(request, "toon_story", max_requests=10)
    story = data.get("story", "")
    if not isinstance(story, str) or not story.strip():
        raise HTTPException(400, "이야기를 입력해주세요.")
    if len(story) > 4000:
        raise HTTPException(400, "이야기가 너무 깁니다. (4000자 이내)")
    character = data.get("character")  # 분석 dict | 자유 텍스트 | None 모두 허용
    if not isinstance(character, (dict, str)):
        character = None
    style = data.get("style", "") if isinstance(data.get("style"), str) else ""
    props = data.get("props") if isinstance(data.get("props"), list) else None
    try:
        max_panels = int(data.get("panels", MAX_PANELS))
    except (TypeError, ValueError):
        max_panels = MAX_PANELS
    try:
        return await asyncio.to_thread(
            storyboard, story, character=character, style=style, props=props, max_panels=max_panels
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:
        raise _ai_error(e) from e


# --- 인스타툰: 업로드한 컷 → 4:5 캐러셀 슬라이드 합성 (job 보관) --------------
@app.post("/api/toon/compose")
async def toon_compose_ep(request: Request, files: list[UploadFile] = File(...),
                          bubble: str = Form("on"), layout: str = Form("single"),
                          canvas: str = Form("1080x1350")):
    _rate_limit(request, "toon_compose", max_requests=20)
    if len(files) > MAX_PANELS + 2:
        raise HTTPException(400, f"캐러셀은 최대 {MAX_PANELS}컷입니다.")
    if layout not in ("single", "grid4"):
        layout = "single"
    try:  # "1080x1350" → (1080, 1350), 범위 클램프
        cw, ch = (int(v) for v in canvas.lower().split("x"))
        cw, ch = max(320, min(cw, 2048)), max(320, min(ch, 2048))
    except Exception:
        cw, ch = 1080, 1350
    raws: list[bytes] = []
    for f in files:
        raw = await _read_image(f, f.filename)
        raws.append(raw)
    if not raws:
        raise HTTPException(400, "컷 이미지를 업로드해주세요.")
    try:
        slides = await asyncio.to_thread(
            compose_carousel, raws, bubble=(bubble != "off"), layout=layout, canvas=(cw, ch)
        )
    except InvalidImageError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        logger.warning("toon_compose_failed error=%s", e)
        raise HTTPException(422, "캐러셀 합성에 실패했습니다.") from e

    _reserve_job_slot()
    job_id = uuid.uuid4().hex
    job = {"platform": "toon", "files": {}, "main_slot": 0, "ts": time.time()}
    items = []
    for i, png in enumerate(slides):
        name = f"toon_{i + 1:02d}.png"
        job["files"][name] = png
        items.append({
            "slot": i, "filename": name, "width": cw, "height": ch,
            "preview": "data:image/png;base64," + base64.b64encode(png).decode(),
        })
    _JOBS[job_id] = job
    return {"job_id": job_id, "count": len(items), "items": items}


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

    _purge_expired_jobs()
    job = _JOBS.get(job_id) if job_id else None
    if job is None:
        _reserve_job_slot()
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
        if rows < 0 or rows > 20 or cols < 0 or cols > 20:
            raise HTTPException(400, "행/열 값은 0~20 사이여야 합니다.")
        base = len(job["files"])  # 여러 시트 업로드 시 이어서 번호
        for f in files:
            raw = await _read_image(f, f.filename)
            try:
                cells = await asyncio.to_thread(split_sheet, raw, rows or None, cols or None)
            except InvalidImageError as e:
                raise HTTPException(400, str(e)) from e
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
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
        except json.JSONDecodeError as e:
            raise HTTPException(400, "slots 형식이 올바르지 않습니다.") from e
        if not isinstance(slot_list, list) or len(slot_list) != len(files):
            raise HTTPException(400, "slots 개수가 파일 개수와 다릅니다.")
        for f, slot_raw in zip(files, slot_list, strict=True):
            try:
                slot_idx = int(slot_raw)
            except (TypeError, ValueError) as e:
                raise HTTPException(400, "slots 값은 정수여야 합니다.") from e
            if slot_idx < 0 or slot_idx >= cap:
                raise HTTPException(400, f"slot 번호는 0~{cap - 1} 범위여야 합니다.")
            raw = await _read_image(f, f.filename)
            jobs_in.append((raw, slot_idx))

    items = []
    for raw, slot in jobs_in:
        try:
            if spec is None:
                png, filename, warns = await asyncio.to_thread(process_original, raw, slot, remove_bg, outline_px)
                w, h = Image.open(io.BytesIO(png)).size
            else:
                png, filename, warns = await asyncio.to_thread(process, raw, spec, slot, remove_bg, outline_px)
                w, h = spec.canvas
        except InvalidImageError as e:
            raise HTTPException(400, str(e)) from e
        except Exception as e:
            logger.warning("process_image_failed slot=%d error=%s", slot, e)
            raise HTTPException(422, "이미지 처리에 실패했습니다.") from e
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
    _purge_expired_jobs()
    job = _JOBS.get(job_id)
    if not job or not job["files"]:
        raise HTTPException(404, "결과를 찾을 수 없거나 만료되었습니다.")
    if job["platform"] in ("original", "toon"):
        zbytes = await asyncio.to_thread(build_zip, None, job["files"])
        fname = "instatoon" if job["platform"] == "toon" else "emoticons"
    else:
        spec = get_spec(job["platform"])
        ms = main_slot if main_slot is not None else job.get("main_slot", 0)
        main_source = job["files"].get(spec.naming.format(i=ms + 1))
        zbytes = await asyncio.to_thread(build_zip, spec, job["files"], main_source=main_source)
        fname = spec.key
    safe_fname = re.sub(r"[^a-zA-Z0-9_-]", "", fname) or "emoticons"
    return Response(
        content=zbytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_fname}_emoticons.zip"'},
    )


# --- 5) SQLite 영속 프로젝트 워크스페이스 CRUD --------------------------------
@app.get("/api/workspaces")
async def list_workspaces_ep(limit: int = 50):
    store = get_workspace_store()
    items = await asyncio.to_thread(store.list_workspaces, limit)
    return {"items": items, "total": len(items)}


@app.post("/api/workspaces")
async def save_workspace_ep(request: Request, data: dict):
    _rate_limit(request, "workspaces_write", max_requests=60)
    if not isinstance(data, dict):
        raise HTTPException(400, "유효한 JSON 객체가 필요합니다.")
    platform = data.get("platform")
    if platform:
        _spec_or_400(str(platform))
    store = get_workspace_store()
    try:
        saved = await asyncio.to_thread(store.create_or_update_workspace, data)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return saved


@app.get("/api/workspaces/{workspace_id}")
async def get_workspace_ep(workspace_id: str):
    store = get_workspace_store()
    ws = await asyncio.to_thread(store.get_workspace, workspace_id)
    if ws is None:
        raise HTTPException(404, "워크스페이스를 찾을 수 없습니다.")
    return ws


@app.delete("/api/workspaces/{workspace_id}")
async def delete_workspace_ep(request: Request, workspace_id: str):
    _rate_limit(request, "workspaces_write", max_requests=60)
    store = get_workspace_store()
    deleted = await asyncio.to_thread(store.delete_workspace, workspace_id)
    if not deleted:
        raise HTTPException(404, "삭제할 워크스페이스를 찾을 수 없습니다.")
    return {"ok": True, "id": workspace_id}


# --- 6) 심사 반려 사전 QA 리포트 ----------------------------------------------
@app.post("/api/qa-review")
async def qa_review_ep(request: Request, data: dict):
    _rate_limit(request, "qa_review", max_requests=60)
    if not isinstance(data, dict):
        raise HTTPException(400, "유효한 JSON 객체가 필요합니다.")
    spec = _spec_or_400(str(data.get("platform") or "kakao_static"))
    slots = data.get("prompts")
    if slots is None:
        slots = data.get("slots")
    if slots is None:
        slots = data.get("situations")
    if not isinstance(slots, list):
        raise HTTPException(400, "prompts(또는 slots/situations) 목록이 필요합니다.")
    image_specs = data.get("image_specs")
    if image_specs is not None and not isinstance(image_specs, list):
        raise HTTPException(400, "image_specs 는 목록이어야 합니다.")

    report = await asyncio.to_thread(review_pack, slots, spec, image_specs=image_specs)

    workspace_id = data.get("workspace_id")
    if isinstance(workspace_id, str) and workspace_id.strip():
        store = get_workspace_store()
        await asyncio.to_thread(
            store.append_qa_snapshot,
            workspace_id.strip(),
            {
                "platform": report["platform"],
                "score": report["score"],
                "grade": report["grade"],
                "summary": report["summary"],
            },
        )
    return report


# --- 7) 원클릭 E2E 스티커 팩 프리뷰 생성 --------------------------------------
@app.post("/api/generate-pack-preview")
async def generate_pack_preview_ep(request: Request, data: dict):
    _rate_limit(request, "pack_preview", max_requests=30)
    if not isinstance(data, dict):
        raise HTTPException(400, "유효한 JSON 객체가 필요합니다.")
    spec = _spec_or_400(str(data.get("platform") or "kakao_static"))
    character = data.get("character") if isinstance(data.get("character"), dict) else {}
    prompts = data.get("prompts") if isinstance(data.get("prompts"), list) else None
    situations = data.get("situations") if isinstance(data.get("situations"), list) else None
    style = data.get("style", "") if isinstance(data.get("style"), str) else ""
    props = data.get("props") if isinstance(data.get("props"), list) else None
    provider_name = data.get("provider") if isinstance(data.get("provider"), str) else None

    try:
        limit = max(1, min(int(data.get("limit", 8)), 24))
    except (TypeError, ValueError):
        limit = 8

    if not prompts:
        # character가 없으면 기본 마스코트 DNA로 프로토타입 팩을 즉시 체험할 수 있게 보정
        base_char = character or {
            "name": "몽이",
            "species_type": "cat",
            "one_line_identity": "a cute round cream mascot character",
            "colors": [
                {"part": "body", "hex": "#FFF3E0", "name": "cream"},
                {"part": "cheeks", "hex": "#FFB6C1", "name": "pink"},
            ],
            "distinctive_features": ["soft rounded ears", "cheerful eyes"],
            "art_style": "flat 2D kawaii sticker",
            "line": {"weight": "bold", "color": "#2E282A"},
        }
        pack = await asyncio.to_thread(
            generate_prompt_pack,
            spec,
            character=base_char,
            situations=situations or None,
            style=style,
            props=props or None,
        )
        prompts = pack["prompts"]
        character = pack["character"]

    try:
        result = await asyncio.to_thread(
            generate_pack_preview,
            prompts,
            character,
            spec,
            limit=limit,
            provider_name=provider_name,
            size=DEFAULT_PREVIEW_SIZE,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from e

    file_map = result.pop("_files", {})
    _reserve_job_slot()
    job_id = uuid.uuid4().hex
    _JOBS[job_id] = {
        "platform": spec.key,
        "files": file_map,
        "main_slot": 0,
        "ts": time.time(),
    }
    result["job_id"] = job_id

    workspace_id = data.get("workspace_id")
    if isinstance(workspace_id, str) and workspace_id.strip():
        store = get_workspace_store()
        await asyncio.to_thread(
            store.append_export_event,
            workspace_id.strip(),
            {"kind": "pack_preview", "provider": result["provider"], "count": result["count"]},
        )

    return result


# --- 8) 수익화 · 크레딧 원장 · 샌드박스 결제 · 3대 플랫폼 심사 통과 리포트 ---
@app.get("/api/billing/plans")
async def billing_plans_ep(workspace_id: str = "default"):
    """요금제 카탈로그(Free / 24종 크레딧팩 / 크리에이터 Pro)와 워크스페이스 크레딧 잔액 반환."""
    store = get_credit_ledger_store()
    account = await asyncio.to_thread(store.get_account, workspace_id)
    pg_live = is_live_pg_configured("toss_payments") or is_live_pg_configured("portone")
    return {
        "plans": get_pricing_catalog(),
        "account": account,
        "pg_mode": "live" if pg_live else "sandbox",
        "demo_coupon_hint": "EMOTICON2026",
    }


@app.post("/api/billing/checkout")
async def billing_checkout_ep(request: Request, data: dict):
    """PG 연동 준비(Toss Payments / PortOne) 주문 생성 (키 미설정 시 안전한 샌드박스 모드)."""
    _rate_limit(request, "billing_checkout", max_requests=30)
    if not isinstance(data, dict):
        raise HTTPException(400, "유효한 JSON 객체가 필요합니다.")
    workspace_id = data.get("workspace_id")
    plan_id = str(data.get("plan_id") or "").strip()
    provider = str(data.get("provider") or "toss_payments").strip()
    store = get_credit_ledger_store()
    try:
        order = await asyncio.to_thread(
            store.create_checkout_order,
            workspace_id,
            plan_id,
            provider=provider,
        )
    except InvalidPlanError as e:
        raise HTTPException(400, str(e)) from e
    return order


@app.post("/api/billing/redeem")
async def billing_redeem_ep(request: Request, data: dict):
    """체험용 데모 쿠폰(EMOTICON2026) 적용 — 워크스페이스당 1회 +2팩 크레딧 ₩0 지급."""
    _rate_limit(request, "billing_redeem", max_requests=20)
    if not isinstance(data, dict):
        raise HTTPException(400, "유효한 JSON 객체가 필요합니다.")
    workspace_id = data.get("workspace_id")
    code = str(data.get("code") or "").strip()
    if not code:
        raise HTTPException(400, "쿠폰 코드를 입력해주세요.")
    store = get_credit_ledger_store()
    try:
        return await asyncio.to_thread(store.redeem_coupon, workspace_id, code)
    except InvalidCouponError as e:
        raise HTTPException(400, str(e)) from e
    except CouponAlreadyRedeemedError as e:
        raise HTTPException(409, str(e)) from e


@app.post("/api/billing/consume")
async def billing_consume_ep(request: Request, data: dict):
    """24종 풀세트 내보내기 크레딧 차감 또는 무료 프리뷰 쿼터 확인."""
    _rate_limit(request, "billing_consume", max_requests=60)
    if not isinstance(data, dict):
        raise HTTPException(400, "유효한 JSON 객체가 필요합니다.")
    workspace_id = data.get("workspace_id")
    reason = str(data.get("reason") or "24종 풀세트 내보내기").strip()[:120]
    reference_id = str(data.get("reference_id") or "").strip()[:80]
    store = get_credit_ledger_store()
    try:
        account = await asyncio.to_thread(
            store.deduct_pack_credit,
            workspace_id,
            reason=reason,
            reference_id=reference_id,
        )
    except InsufficientCreditsError as e:
        raise HTTPException(402, str(e)) from e
    return {"ok": True, "account": account}


@app.post("/api/qa/approval-report")
async def qa_approval_report_ep(request: Request, data: dict):
    """카카오톡 · LINE · 네이버 OGQ 3대 플랫폼 동시 심사 통과 리포트 생성."""
    _rate_limit(request, "qa_approval_report", max_requests=60)
    if not isinstance(data, dict):
        raise HTTPException(400, "유효한 JSON 객체가 필요합니다.")
    slots = data.get("prompts")
    if slots is None:
        slots = data.get("slots")
    if slots is None:
        slots = data.get("situations")
    if not isinstance(slots, list):
        raise HTTPException(400, "prompts(또는 slots/situations) 목록이 필요합니다.")

    primary_platform = str(data.get("primary_platform") or data.get("platform") or "kakao_static").strip()
    image_specs = data.get("image_specs")
    if image_specs is not None and not isinstance(image_specs, list):
        raise HTTPException(400, "image_specs 는 목록이어야 합니다.")
    character = data.get("character") if isinstance(data.get("character"), dict) else None

    report = await asyncio.to_thread(
        generate_approval_readiness_report,
        slots,
        primary_platform=primary_platform,
        image_specs=image_specs,
        character=character,
    )

    workspace_id = data.get("workspace_id")
    if isinstance(workspace_id, str) and workspace_id.strip():
        store = get_workspace_store()
        await asyncio.to_thread(
            store.append_qa_snapshot,
            workspace_id.strip(),
            {
                "platform": report["primary_platform"],
                "score": report["overall_score"],
                "grade": report["overall_grade"],
                "summary": f"[3대 플랫폼 심사 리포트] {report['readiness_label']}",
            },
        )
    return report


def _spec_or_400(platform: str):
    try:
        return get_spec(platform)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
