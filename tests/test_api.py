"""backend/main.py FastAPI 엔드포인트·보안 헤더·레이트 리미터·에러 처리 통합 테스트."""

import io
import time
import zipfile

from conftest import SAMPLE_CHARACTER, make_png
from PIL import Image

import backend.main as main_mod
from emoticon.images import process
from emoticon.specs import get_spec


def test_health_and_security_headers(client):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "emoticon-studio"
    assert body["platforms"] >= 10
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "SAMEORIGIN"
    assert "content-security-policy" in res.headers


def test_metadata_endpoints(client):
    assert client.get("/api/specs").status_code == 200
    assert "naver_ogq" in client.get("/api/specs").json()
    assert "basic" in client.get("/api/themes").json()
    assert "bounce" in client.get("/api/motions").json()
    assert "엄마" in client.get("/api/personas?theme=family").json()["personas"]
    sits = client.get("/api/situations?theme=work&count=5").json()["situations"]
    assert len(sits) == 5


def test_404_json_vs_html(client):
    api_404 = client.get("/api/does-not-exist")
    assert api_404.status_code == 404
    assert api_404.headers["content-type"].startswith("application/json")

    page_404 = client.get("/does-not-exist")
    assert page_404.status_code == 404
    assert "text/html" in page_404.headers["content-type"]


def test_validate_endpoint_pass_fail_and_corrupt(client):
    spec = get_spec("kakao_static")
    good_png, _, _ = process(make_png(), spec, slot=0, remove_bg="off")
    res = client.post(
        "/api/validate",
        data={"platform": "kakao_static"},
        files=[("files", ("01.png", good_png, "image/png"))],
    )
    assert res.status_code == 200
    body = res.json()
    assert body["passed"] is True
    assert body["summary"]["passed_files"] == 1

    # 손상된 이미지 → HTTP 400 (500 금지)
    res_bad = client.post(
        "/api/validate",
        data={"platform": "kakao_static"},
        files=[("files", ("broken.png", b"not-a-png", "image/png"))],
    )
    assert res_bad.status_code == 400

    # 빈 파일 → HTTP 400
    res_empty = client.post(
        "/api/validate",
        data={"platform": "kakao_static"},
        files=[("files", ("empty.png", b"", "image/png"))],
    )
    assert res_empty.status_code == 400


def test_process_images_and_download_zip_flow(client):
    png = make_png()
    res = client.post(
        "/api/process-images",
        data={"platform": "kakao_static", "remove_bg": "off", "outline_px": "4"},
        files=[("files", ("cut1.png", png, "image/png"))],
    )
    assert res.status_code == 200
    body = res.json()
    assert body["count_done"] == 1
    assert body["items"][0]["filename"] == "01.png"
    assert body["items"][0]["width"] == 360

    zip_res = client.get(f"/api/download-zip?job_id={body['job_id']}")
    assert zip_res.status_code == 200
    assert zip_res.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zip_res.content)) as z:
        assert "01.png" in z.namelist()
        assert "tab.png" in z.namelist()


def test_process_images_rejects_bad_inputs(client):
    png = make_png()
    # 음수 슬롯 → 400
    res_neg = client.post(
        "/api/process-images",
        data={"platform": "kakao_static", "slots": "[-1]"},
        files=[("files", ("a.png", png, "image/png"))],
    )
    assert res_neg.status_code == 400

    # 손상 이미지 → 400
    res_corrupt = client.post(
        "/api/process-images",
        data={"platform": "kakao_static"},
        files=[("files", ("a.png", b"corrupt", "image/png"))],
    )
    assert res_corrupt.status_code == 400

    # 미지원 MIME → 400
    res_mime = client.post(
        "/api/process-images",
        data={"platform": "kakao_static"},
        files=[("files", ("a.txt", b"hello", "text/plain"))],
    )
    assert res_mime.status_code == 400

    # 없는 job_id 다운로드 → 404
    assert client.get("/api/download-zip?job_id=missing").status_code == 404


def test_animate_endpoint_valid_and_corrupt(client):
    png = make_png(size=(200, 200))
    res = client.post(
        "/api/animate",
        data={"motion": "bounce", "platform": "slack", "fps": "10"},
        files={"file": ("cat.png", png, "image/png")},
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/webp"
    anim = Image.open(io.BytesIO(res.content))
    assert anim.format == "WEBP" and anim.size == (128, 128)

    # 손상된 이미지(original 모드 포함) → HTTP 400 (기존 500 크래시 회귀 방지)
    res_corrupt = client.post(
        "/api/animate",
        data={"motion": "bounce", "platform": ""},
        files={"file": ("broken.png", b"garbage", "image/png")},
    )
    assert res_corrupt.status_code == 400


def test_animate_endpoint_fps_loop_and_pingpong_params(client):
    png = make_png(size=(200, 200))
    res = client.post(
        "/api/animate",
        data={"motion": "wobble", "platform": "kakao_static", "fps": "18", "loop": "1", "pingpong": "true"},
        files={"file": ("cat.png", png, "image/png")},
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/webp"
    anim = Image.open(io.BytesIO(res.content))
    assert anim.format == "WEBP"
    assert anim.size == (360, 360)
    assert anim.info.get("loop") == 1


def test_frontend_ui_markers_for_grid_motion_and_kakao_theme(client):
    html = client.get("/").text
    js = client.get("/static/js/app.js").text
    css = client.get("/static/css/style.css").text

    # 1. Animated FPS / loop preview controls
    assert 'id="animFps" min="4" max="20"' in html
    assert 'id="animLoopMode"' in html
    assert 'data-loop-mode="infinite"' in html
    assert 'data-loop-mode="once"' in html
    assert 'data-loop-mode="pingpong"' in html
    assert 'id="animPlayToggle"' in html
    assert 'id="animRestartBtn"' in html
    assert "animLiveCanvas" in js
    assert "PINGPONG_SEQ" in js
    assert "trimTransparentCanvas" in js
    assert "accum = Math.min(accum + dt, frameMs * 4)" in js

    # 2. Sheet cut visual grid overlay
    assert 'id="cutGridOverlayBox"' in html
    assert 'id="cutGridOverlay"' in html
    assert 'id="cutGridPresets"' in html
    assert "renderCutGridOverlay" in js
    assert "sheet-grid-cell" in js and ".sheet-grid-cell" in css
    assert "sheet-grid-idx" in js and ".sheet-grid-idx" in css

    # 3. Sticky Kakao light/dark/transparent messenger preview toggle
    assert "chat-controls-sticky" in html and ".chat-controls-sticky" in css
    assert "☀️ 라이트 카톡" in html
    assert "🌙 다크 카톡" in html
    assert "🏁 투명" in html
    assert 'data-theme="kakao-light"' in html
    assert 'data-theme="kakao-dark"' in html
    assert 'data-theme="transparent"' in html
    assert 'id="chkHaloHint"' in html
    assert ".iphone.iphone-kakao-light" in css
    assert ".iphone.iphone-kakao-dark" in css


def test_analyze_sketch_and_prompts_endpoints(client, monkeypatch):
    monkeypatch.setattr("emoticon.generate.analyze_sketch", lambda img: SAMPLE_CHARACTER)
    png = make_png()
    res = client.post(
        "/api/analyze-sketch",
        data={"platform": "telegram", "style": "cute"},
        files={"file": ("sketch.png", png, "image/png")},
    )
    assert res.status_code == 200
    assert res.json()["character"]["name"] == "몽이"
    assert len(res.json()["prompts"]) == 8

    # 손상 스케치 → 400
    res_corrupt = client.post(
        "/api/analyze-sketch",
        data={"platform": "telegram"},
        files={"file": ("broken.png", b"bad", "image/png")},
    )
    assert res_corrupt.status_code == 400

    # /api/prompts
    res_p = client.post(
        "/api/prompts",
        json={"platform": "slack", "character": SAMPLE_CHARACTER, "situations": ['인사 "안녕!"']},
    )
    assert res_p.status_code == 200
    assert res_p.json()["prompts"][0]["message"] == "안녕!"

    # /api/image-prompt
    res_ip = client.post("/api/image-prompt", json={"subject": "강아지", "style": "pixel"})
    assert res_ip.status_code == 200
    assert "pixel-art" in res_ip.json()["prompt"]
    assert client.post("/api/image-prompt", json={"subject": "   "}).status_code == 400


def test_toon_endpoints(client, monkeypatch):
    monkeypatch.setattr(
        main_mod,
        "storyboard",
        lambda story, **kw: {"count": 1, "panels": [{"index": 1, "scene": "cat", "dialogue": "안녕", "prompt": "p"}]},
    )
    res_story = client.post("/api/toon/story", json={"story": "고양이 일상"})
    assert res_story.status_code == 200
    assert res_story.json()["count"] == 1

    cut = make_png(bg=(255, 255, 255, 255))
    res_comp = client.post(
        "/api/toon/compose",
        data={"bubble": "on", "layout": "single", "canvas": "1080x1350"},
        files=[("files", ("c1.png", cut, "image/png"))],
    )
    assert res_comp.status_code == 200
    assert res_comp.json()["count"] == 1

    res_bad = client.post(
        "/api/toon/compose",
        files=[("files", ("bad.png", b"nope", "image/png"))],
    )
    assert res_bad.status_code == 400


def test_feedback_and_admin_endpoints(client, monkeypatch):
    monkeypatch.setenv("ADMIN_KEY", "secret-admin-key")
    res_fb = client.post("/api/feedback", json={"type": "건의", "message": "좋아요", "email": "a@b.com"})
    assert res_fb.status_code == 200

    # 인증 실패 → 403
    assert client.get("/api/admin/stats").status_code == 403
    assert client.get("/api/admin/stats?key=wrong").status_code == 403

    # X-Admin-Key 헤더 인증 → 200
    stats = client.get("/api/admin/stats", headers={"X-Admin-Key": "secret-admin-key"})
    assert stats.status_code == 200
    assert stats.json()["feedback_count"] == 1

    # limit=0 클램프 회귀 검증 (1개 반환, 전체 리스트 덤프 금지)
    fb_list = client.get("/api/admin/feedback?limit=0", headers={"X-Admin-Key": "secret-admin-key"})
    assert fb_list.status_code == 200
    assert len(fb_list.json()["items"]) == 1


def test_rate_limiter_enforces_and_preserves_long_windows():
    limiter = main_mod.RateLimiter()
    assert limiter.is_allowed("ip:ep", max_requests=2, window_seconds=60) is True
    assert limiter.is_allowed("ip:ep", max_requests=2, window_seconds=60) is True
    assert limiter.is_allowed("ip:ep", max_requests=2, window_seconds=60) is False
    limiter.reset()
    assert limiter.is_allowed("ip:ep", max_requests=2, window_seconds=60) is True


def test_unexpired_jobs_at_capacity_not_evicted_by_health_or_download(client):
    png = make_png()
    now = time.time()
    for i in range(main_mod._MAX_JOBS):
        main_mod._JOBS[f"job-{i:03d}"] = {
            "platform": "original",
            "files": {"01.png": png},
            "main_slot": 0,
            "ts": now - (main_mod._MAX_JOBS - i),
        }
    assert len(main_mod._JOBS) == main_mod._MAX_JOBS

    # /health 호출로 만료되지 않은 100개 job 이 삭제되면 안 됨
    res_health = client.get("/health")
    assert res_health.status_code == 200
    assert res_health.json()["jobs_active"] == main_mod._MAX_JOBS
    assert len(main_mod._JOBS) == main_mod._MAX_JOBS

    # /api/download-zip 호출로도 가장 오래된 job 을 포함해 삭제되면 안 됨
    res_zip = client.get("/api/download-zip?job_id=job-000")
    assert res_zip.status_code == 200
    assert len(main_mod._JOBS) == main_mod._MAX_JOBS
    assert "job-000" in main_mod._JOBS

    # 기존 job 업데이트(/api/process-images + job_id)에서도 100개 유지
    res_upd = client.post(
        "/api/process-images",
        data={"platform": "original", "job_id": "job-000", "remove_bg": "off"},
        files=[("files", ("cut.png", png, "image/png"))],
    )
    assert res_upd.status_code == 200
    assert len(main_mod._JOBS) == main_mod._MAX_JOBS
    assert "job-000" in main_mod._JOBS


def test_admin_auth_handles_non_ascii_keys_without_500(client, monkeypatch):
    monkeypatch.setenv("ADMIN_KEY", "관리자-비밀키-🔑")

    # 일치하는 비ASCII 쿼리 키 → 200
    res_ok = client.get("/api/admin/stats", params={"key": "관리자-비밀키-🔑"})
    assert res_ok.status_code == 200

    # 불일치 비ASCII 쿼리 키 → 403 (TypeError/500 금지)
    res_bad = client.get("/api/admin/stats", params={"key": "틀린-비밀키"})
    assert res_bad.status_code == 403

    # ASCII ADMIN_KEY 환경에서 비ASCII 쿼리 키 → 403 (TypeError/500 금지)
    monkeypatch.setenv("ADMIN_KEY", "ascii-secret")
    res_mixed = client.get("/api/admin/stats", params={"key": "한글키"})
    assert res_mixed.status_code == 403


def test_my_work_json_backup_ui_and_js_markers(client):
    html = client.get("/").text
    js = client.get("/static/js/app.js").text
    css = client.get("/static/css/style.css").text

    # 1. Backup / Restore UI buttons, hidden JSON file input, and toast element
    assert 'id="myWorkExportBtn"' in html
    assert "💾 백업 저장(.json)" in html
    assert 'id="myWorkImportBtn"' in html
    assert "📂 백업 불러오기" in html
    assert 'id="myWorkImportInput"' in html
    assert 'accept="application/json,.json"' in html
    assert 'id="myWorkToast"' in html
    assert ".mywork-toast" in css

    # 2. JS export/import functions, versioned schema, size limit, and sanitization
    assert "function exportMyWorkBackup()" in js
    assert "async function importMyWorkBackup(file)" in js
    assert 'MY_WORK_BACKUP_SCHEMA = "emoticon-studio-my-work"' in js
    assert "MY_WORK_BACKUP_VERSION = 1" in js
    assert "MY_WORK_BACKUP_MAX_BYTES = 5 * 1024 * 1024" in js
    assert "emoticon-studio-backup-" in js
    assert "function parseMyWorkBackupPayload(parsed)" in js
    assert "function sanitizeBackupItem(raw)" in js
    assert "function isSafeThumbnailUrl(url)" in js
    assert "data:image\\/(?:png|jpeg|jpg|webp|gif);base64," in js
    assert "javascript|vbscript|data:text\\/html|data:image\\/svg\\+xml" in js
    assert "건 복원 완료" in js
