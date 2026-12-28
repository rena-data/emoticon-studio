"""전략적 제품 업그레이드 통합·단위 테스트.

1. SQLite 영속 프로젝트 워크스페이스 (WorkspaceStore & CRUD API)
2. 심사 반려 사전 QA 리뷰어 (qa_reviewer & POST /api/qa-review)
3. 플러거블 E2E 스티커 팩 프리뷰 프로바이더 (image_provider & POST /api/generate-pack-preview)
4. 프론트엔드 Studio Tooling Light UI 마커
"""

import base64
import io
import zipfile

import pytest
from conftest import SAMPLE_CHARACTER
from PIL import Image

from emoticon.generate import build_prompts
from emoticon.image_provider import (
    DEFAULT_PREVIEW_SIZE,
    GeminiImagenProvider,
    StickerPrototypeRenderer,
    generate_pack_preview,
    get_image_provider,
)
from emoticon.qa_reviewer import review_pack
from emoticon.specs import get_spec
from emoticon.workspace_store import WorkspaceStore, get_workspace_store

# =============================================================================
# 1. SQLite Persistent Project Workspace
# =============================================================================


def test_workspace_store_crud_and_env_override(tmp_path, monkeypatch):
    db_file = tmp_path / "custom_ws.db"
    monkeypatch.setenv("EMOTICON_WORKSPACE_DB", str(db_file))
    store = get_workspace_store()
    assert store.db_path == db_file
    assert store.list_workspaces() == []

    # Create
    created = store.create_or_update_workspace({
        "name": "몽이 카톡 32종",
        "platform": "kakao_static",
        "style": "cute",
        "props": ["a warm scarf"],
        "character": SAMPLE_CHARACTER,
        "slots": [{"id": 1, "expression": "기쁨", "message": "안녕!", "status": "ready"}],
        "qa_snapshot": {"platform": "kakao_static", "score": 92, "grade": "S"},
        "export_event": {"kind": "pack_preview", "count": 8},
    })
    ws_id = created["id"]
    assert created["name"] == "몽이 카톡 32종"
    assert created["character"]["name"] == "몽이"
    assert len(created["slots"]) == 1
    assert len(created["qa_snapshots"]) == 1
    assert created["latest_qa"]["grade"] == "S"
    assert len(created["export_history"]) == 1

    # List summary
    listed = store.list_workspaces()
    assert len(listed) == 1
    assert listed[0]["id"] == ws_id
    assert listed[0]["slot_count"] == 1
    assert listed[0]["latest_qa_score"] == 92
    assert listed[0]["latest_qa_grade"] == "S"
    assert listed[0]["export_count"] == 1

    # Update preserves created_at and appends new QA snapshot
    updated = store.append_qa_snapshot(ws_id, {"platform": "kakao_static", "score": 95, "grade": "S"})
    assert updated is not None
    assert updated["created_at"] == created["created_at"]
    assert len(updated["qa_snapshots"]) == 2
    assert updated["latest_qa"]["score"] == 95

    # Re-instantiate from same SQLite file to verify persistence
    reloaded = WorkspaceStore(db_path=db_file).get_workspace(ws_id)
    assert reloaded is not None
    assert reloaded["name"] == "몽이 카톡 32종"
    assert len(reloaded["qa_snapshots"]) == 2

    # Delete
    assert store.delete_workspace(ws_id) is True
    assert store.delete_workspace(ws_id) is False
    assert store.get_workspace(ws_id) is None


def test_workspace_api_crud_endpoints(client):
    # Initially empty
    res_empty = client.get("/api/workspaces")
    assert res_empty.status_code == 200
    assert res_empty.json() == {"items": [], "total": 0}

    # POST create
    res_create = client.post(
        "/api/workspaces",
        json={
            "name": "라인 24종 프로젝트",
            "platform": "line_sticker",
            "character": SAMPLE_CHARACTER,
            "slots": [
                {"id": 1, "expression": "기쁨", "message": "안녕!"},
                {"id": 2, "expression": "감사", "message": "고마워"},
            ],
        },
    )
    assert res_create.status_code == 200
    ws = res_create.json()
    ws_id = ws["id"]
    assert ws["platform"] == "line_sticker"
    assert len(ws["slots"]) == 2

    # GET list
    res_list = client.get("/api/workspaces")
    assert res_list.status_code == 200
    assert res_list.json()["total"] == 1
    assert res_list.json()["items"][0]["id"] == ws_id

    # GET single
    res_get = client.get(f"/api/workspaces/{ws_id}")
    assert res_get.status_code == 200
    assert res_get.json()["character"]["name"] == "몽이"

    # Invalid platform rejected
    res_bad_plat = client.post("/api/workspaces", json={"name": "x", "platform": "unknown_plat"})
    assert res_bad_plat.status_code == 400

    # DELETE
    res_del = client.delete(f"/api/workspaces/{ws_id}")
    assert res_del.status_code == 200
    assert res_del.json()["ok"] is True

    # GET / DELETE missing -> 404
    assert client.get(f"/api/workspaces/{ws_id}").status_code == 404
    assert client.delete(f"/api/workspaces/{ws_id}").status_code == 404


# =============================================================================
# 2. AI Approval QA Reviewer
# =============================================================================


def test_qa_reviewer_high_score_for_balanced_taxonomy():
    spec = get_spec("kakao_static")
    prompts = build_prompts(SAMPLE_CHARACTER, spec)
    report = review_pack(prompts, spec)

    assert report["platform"] == "kakao_static"
    assert report["slot_count"] == 32
    assert report["expected_count"] == 32
    assert 80 <= report["score"] <= 100
    assert report["grade"] in ("S", "A")
    assert len(report["categories"]) == 5
    assert isinstance(report["suggestions"], list) and len(report["suggestions"]) >= 1


def test_qa_reviewer_detects_duplicates_long_text_skew_and_spec_issues():
    bad_slots = [
        {"id": 1, "expression": "파이팅", "message": "오늘도 파이팅 넘치게 화이팅합시다!!"},
        {"id": 2, "expression": "화이팅", "message": "화이팅"},
        {"id": 3, "expression": "파이팅", "message": "파이팅"},
        {"id": 4, "expression": "기쁨", "message": "너무너무너무너무길어서읽기어려운문구"},
        {"id": 5, "expression": "", "message": ""},
    ]
    image_specs = [
        {"width": 500, "height": 500, "size_bytes": 400 * 1024, "has_alpha": False, "dpi": 36},
    ]
    report = review_pack(bad_slots, "kakao_static", image_specs=image_specs)

    assert report["score"] < 65
    assert report["grade"] == "C"
    risk_cats = {r["category"] for r in report["risks"]}
    assert "duplicate_concepts" in risk_cats
    assert "text_legibility" in risk_cats
    assert "spec_compliance" in risk_cats
    assert any("중복" in s or "교체" in s for s in report["suggestions"])


def test_qa_reviewer_empty_slots_edge_case():
    report = review_pack([], "naver_ogq")
    assert report["score"] == 0
    assert report["grade"] == "C"
    assert report["slot_count"] == 0
    assert report["expected_count"] == 24
    assert len(report["suggestions"]) >= 1


def test_qa_review_api_and_workspace_snapshot_hook(client):
    ws = client.post(
        "/api/workspaces",
        json={"name": "QA 연동 테스트", "platform": "telegram", "character": SAMPLE_CHARACTER},
    ).json()

    prompts = build_prompts(SAMPLE_CHARACTER, get_spec("telegram"))
    res = client.post(
        "/api/qa-review",
        json={"platform": "telegram", "prompts": prompts, "workspace_id": ws["id"]},
    )
    assert res.status_code == 200
    body = res.json()
    assert 0 <= body["score"] <= 100
    assert body["grade"] in ("S", "A", "B", "C")
    assert len(body["categories"]) == 5

    # QA 스냅샷이 워크스페이스에 자동 기록되었는지 검증
    ws_after = client.get(f"/api/workspaces/{ws['id']}").json()
    assert len(ws_after["qa_snapshots"]) == 1
    assert ws_after["latest_qa"]["score"] == body["score"]


# =============================================================================
# 3. Pluggable E2E Sticker Pack Preview Provider
# =============================================================================


def test_prototype_renderer_produces_transparent_360x320_png():
    renderer = StickerPrototypeRenderer()
    spec = get_spec("kakao_static")
    prompts = build_prompts(SAMPLE_CHARACTER, spec)[:4]

    result = generate_pack_preview(prompts, SAMPLE_CHARACTER, spec, limit=4)
    assert result["provider"] == "prototype"
    assert result["count"] == 4
    assert (result["width"], result["height"]) == DEFAULT_PREVIEW_SIZE

    for item in result["items"]:
        assert item["preview"].startswith("data:image/png;base64,")
        raw = base64.b64decode(item["preview"].split(",", 1)[1])
        with Image.open(io.BytesIO(raw)) as im:
            assert im.format == "PNG"
            assert im.size == (360, 320)
            assert im.mode == "RGBA"
            alpha_min, alpha_max = im.getchannel("A").getextrema()
            assert alpha_min == 0 and alpha_max > 0  # 투명 배경 + 불투명 스티커 콘텐츠

    assert isinstance(renderer, type(get_image_provider("prototype")))


def test_gemini_imagen_provider_guard_when_disabled(monkeypatch):
    monkeypatch.delenv("ENABLE_GEMINI_IMAGEN", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    provider = GeminiImagenProvider()
    assert provider.is_enabled() is False
    with pytest.raises(RuntimeError):
        provider.generate_sticker({"id": 1, "expression": "기쁨"}, SAMPLE_CHARACTER, get_spec("kakao_static"))


def test_generate_pack_preview_api_and_zip_download(client):
    res = client.post(
        "/api/generate-pack-preview",
        json={
            "platform": "naver_ogq",
            "character": SAMPLE_CHARACTER,
            "situations": ['기쁨 "안녕!"', '화남 "흥!"', '사랑 "좋아해"'],
            "limit": 3,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["provider"] == "prototype"
    assert body["count"] == 3
    assert body["width"] == 360 and body["height"] == 320
    assert body["job_id"]
    assert body["items"][0]["preview"].startswith("data:image/png;base64,")

    # 생성된 프리뷰 팩을 바로 ZIP으로 다운로드 가능
    zres = client.get(f"/api/download-zip?job_id={body['job_id']}")
    assert zres.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zres.content)) as z:
        names = z.namelist()
        assert "01.png" in names and "03.png" in names


# =============================================================================
# 4. Frontend Studio Tooling Light UI Integration Markers
# =============================================================================


def test_frontend_strategic_upgrade_ui_markers(client):
    html = client.get("/").text
    js = client.get("/static/js/app.js").text
    css = client.get("/static/css/style.css").text

    # 워크스페이스 저장/불러오기
    assert 'id="workspaceBar"' in html
    assert 'id="wsSaveBtn"' in html
    assert 'id="wsLoadBtn"' in html
    assert 'id="wsDeleteBtn"' in html
    assert "워크스페이스 저장" in html
    assert "/api/workspaces" in js

    # 원클릭 팩 프리뷰 생성
    assert 'id="genPreviewBtn"' in html
    assert "원클릭 팩 프리뷰 생성" in html
    assert 'id="packPreviewPanel"' in html
    assert "/api/generate-pack-preview" in js

    # 심사 반려 사전 QA 리포트
    assert 'id="runQaBtn"' in html
    assert "심사 반려 사전 QA 리포트" in html
    assert 'id="qaReportPanel"' in html
    assert "/api/qa-review" in js

    # Studio Tooling Light CSS
    assert ".studio-toolbar" in css
    assert ".studio-panel" in css
    assert ".qa-score-pill" in css
