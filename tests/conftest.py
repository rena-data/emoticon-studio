"""Pytest 공용 픽스처 및 오프라인 테스트 헬퍼."""

import io
import sys
import types as pytypes

import pytest
from PIL import Image, ImageDraw


def _install_genai_stub_if_missing() -> None:
    """로컬 오프라인 환경에 google-genai 미설치 시 임포트용 경량 스텁 제공.
    CI(pip install -r requirements-dev.txt)에서는 실제 google-genai 패키지가 사용된다."""
    try:
        import google.genai  # noqa: F401
        return
    except ImportError:
        pass

    google_mod = sys.modules.get("google") or pytypes.ModuleType("google")
    genai_mod = pytypes.ModuleType("google.genai")
    types_mod = pytypes.ModuleType("google.genai.types")

    class _Part:
        def __init__(self, data: bytes = b"", mime_type: str = ""):
            self.data = data
            self.mime_type = mime_type

        @classmethod
        def from_bytes(cls, *, data: bytes, mime_type: str):
            return cls(data=data, mime_type=mime_type)

    class _GenerateContentConfig:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class _Client:
        def __init__(self, api_key: str | None = None):
            self.api_key = api_key

    types_mod.Part = _Part
    types_mod.GenerateContentConfig = _GenerateContentConfig
    genai_mod.types = types_mod
    genai_mod.Client = _Client
    google_mod.genai = genai_mod

    sys.modules["google"] = google_mod
    sys.modules["google.genai"] = genai_mod
    sys.modules["google.genai.types"] = types_mod


_install_genai_stub_if_missing()


def make_png(
    size: tuple[int, int] = (400, 400),
    bg: tuple[int, int, int, int] = (0, 0, 0, 0),
    fg: tuple[int, int, int, int] = (230, 120, 90, 255),
    box: tuple[int, int, int, int] | None = None,
    dpi: tuple[int, int] | None = (72, 72),
    mode: str = "RGBA",
) -> bytes:
    """테스트용 합성 PNG 바이트 생성."""
    im = Image.new(mode, size, bg if mode == "RGBA" else bg[:3])
    draw = ImageDraw.Draw(im)
    if box is None:
        m = max(10, min(size) // 6)
        box = (m, m, size[0] - m, size[1] - m)
    draw.ellipse(list(box), fill=fg if mode == "RGBA" else fg[:3])
    buf = io.BytesIO()
    save_kwargs = {"format": "PNG"}
    if dpi is not None:
        save_kwargs["dpi"] = dpi
    im.save(buf, **save_kwargs)
    return buf.getvalue()


def make_jpeg(size: tuple[int, int] = (300, 200), color: tuple[int, int, int] = (255, 255, 255)) -> bytes:
    im = Image.new("RGB", size, color)
    ImageDraw.Draw(im).rectangle([40, 40, size[0] - 40, size[1] - 40], fill=(40, 120, 200))
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    return buf.getvalue()


SAMPLE_CHARACTER = {
    "name": "몽이",
    "species_type": "cat",
    "one_line_identity": "a round chubby cream-white kitten",
    "colors": [
        {"part": "body", "hex": "#FFF3E0", "name": "cream"},
        {"part": "cheeks", "hex": "#FFB6C1", "name": "pink"},
    ],
    "distinctive_features": ["heart-shaped ear tips", "tiny yellow scarf"],
    "accessories": ["tiny yellow scarf"],
    "art_style": "flat 2D kawaii sticker",
    "line": {"weight": "bold", "color": "#3a2e2e"},
    "shape_language": "rounded soft",
    "shading": "flat",
    "consistency_anchors": ["same 5-color palette", "2-head-tall ratio"],
    "negative": ["no 3D render", "no watermark"],
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """격리된 FastAPI TestClient (레이트 리미터·잡·피드백 파일 초기화)."""
    from fastapi.testclient import TestClient

    import backend.main as main_mod

    main_mod._limiter.reset()
    main_mod._JOBS.clear()
    main_mod._USAGE.clear()
    monkeypatch.setattr(main_mod, "_FEEDBACK_FILE", tmp_path / "feedback.jsonl")
    monkeypatch.setenv("EMOTICON_WORKSPACE_DB", str(tmp_path / "workspaces.db"))
    monkeypatch.setenv("EMOTICON_BILLING_DB", str(tmp_path / "billing.db"))
    monkeypatch.delenv("ADMIN_KEY", raising=False)
    monkeypatch.delenv("TOSS_PAYMENTS_CLIENT_KEY", raising=False)
    monkeypatch.delenv("TOSS_PAYMENTS_SECRET_KEY", raising=False)
    monkeypatch.delenv("PORTONE_STORE_ID", raising=False)
    monkeypatch.delenv("PORTONE_API_SECRET", raising=False)
    return TestClient(main_mod.app)
