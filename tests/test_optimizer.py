"""emoticon/optimizer.py 및 POST /api/optimize 단위·통합 테스트."""

import io
import random

import pytest
from conftest import make_jpeg, make_png
from PIL import Image, ImageDraw

from emoticon.images import InvalidImageError
from emoticon.optimizer import optimize_for_platform
from emoticon.specs import PLATFORMS, get_spec
from emoticon.validator import validate_image


def _make_noisy_rgba_png(size: tuple[int, int] = (420, 420), seed: int = 42) -> bytes:
    """엔트로피가 높아 일반 PNG 압축으로는 용량이 큰 합성 RGBA 이미지 생성."""
    rng = random.Random(seed)
    w, h = size
    buf = bytearray(w * h * 4)
    margin = 20
    idx = 0
    for y in range(h):
        in_y = margin <= y < h - margin
        for x in range(w):
            if in_y and margin <= x < w - margin:
                buf[idx] = rng.randrange(256)
                buf[idx + 1] = rng.randrange(256)
                buf[idx + 2] = rng.randrange(256)
                buf[idx + 3] = 255
            else:
                buf[idx] = 0
                buf[idx + 1] = 0
                buf[idx + 2] = 0
                buf[idx + 3] = 0
            idx += 4
    img = Image.frombytes("RGBA", size, bytes(buf))
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


@pytest.mark.parametrize("platform", list(PLATFORMS.keys()))
def test_optimize_all_platforms_passes_validator(platform):
    spec = get_spec(platform)
    raw = make_jpeg(size=(500, 320))
    res = optimize_for_platform(raw, platform, kind="main", remove_bg=True)

    assert res["format"] == "PNG"
    assert (res["width"], res["height"]) == spec.canvas
    assert res["within_limit"] is True
    assert res["size_bytes"] == len(res["bytes"])
    assert res["size_kb"] == round(len(res["bytes"]) / 1024, 2)
    assert "edge_bg_removed" in res["actions"]
    assert any(a.startswith("resized:") for a in res["actions"])

    report = validate_image(res["bytes"], spec, filename="optimized.png")
    assert report["passed"] is True
    assert report["summary"]["failed"] == 0
    assert report["summary"]["warnings"] == 0


def test_optimize_kind_tab_and_cover():
    raw = make_png(size=(400, 400))

    tab_ogq = optimize_for_platform(raw, "naver_ogq", kind="tab")
    assert (tab_ogq["width"], tab_ogq["height"]) == (96, 74)

    cover_ogq = optimize_for_platform(raw, "naver_ogq", kind="cover")
    assert (cover_ogq["width"], cover_ogq["height"]) == (240, 240)

    tab_kakao = optimize_for_platform(raw, "kakao_static", kind="tab")
    assert (tab_kakao["width"], tab_kakao["height"]) == (78, 78)


def test_optimize_remove_bg_clears_solid_background():
    im = Image.new("RGB", (240, 240), (255, 255, 255))
    ImageDraw.Draw(im).rectangle([70, 70, 170, 170], fill=(30, 90, 200))
    buf = io.BytesIO()
    im.save(buf, format="PNG")

    res = optimize_for_platform(buf.getvalue(), "kakao_static", remove_bg=True)
    out = Image.open(io.BytesIO(res["bytes"])).convert("RGBA")
    assert out.getpixel((0, 0))[3] == 0
    assert out.getpixel((180, 180))[3] == 255
    assert "edge_bg_removed" in res["actions"]


def test_optimize_preserves_semitransparent_rgba_values():
    """반투명 픽셀(alpha=128)이 투명 캔버스 배치 시 이중 알파 합성 없이 정확한 RGBA 값을 유지해야 한다."""
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([20, 20, 179, 179], fill=(200, 100, 50, 128))
    buf = io.BytesIO()
    im.save(buf, format="PNG")

    res = optimize_for_platform(buf.getvalue(), "kakao_static", padding_ratio=0.06)
    out = Image.open(io.BytesIO(res["bytes"])).convert("RGBA")

    # 캔버스 정중앙 내부 픽셀은 이중 알파 합성(alpha=64, RGB 절반) 없이 원본 반투명 RGBA 를 보존해야 한다
    r, g, b, a = out.getpixel((180, 180))
    assert a == 128
    assert abs(r - 200) <= 1 and abs(g - 100) <= 1 and abs(b - 50) <= 1
    # 여백 코너는 완전 투명 유지
    assert out.getpixel((0, 0))[3] == 0


def test_optimize_padding_ratio_controls_margin():
    raw = make_png(size=(300, 300), box=(0, 0, 300, 300))

    tight = optimize_for_platform(raw, "kakao_static", padding_ratio=0.04)
    padded = optimize_for_platform(raw, "kakao_static", padding_ratio=0.20)

    bb_tight = Image.open(io.BytesIO(tight["bytes"])).convert("RGBA").getchannel("A").getbbox()
    bb_padded = Image.open(io.BytesIO(padded["bytes"])).convert("RGBA").getchannel("A").getbbox()
    assert bb_tight is not None and bb_padded is not None
    assert (bb_padded[2] - bb_padded[0]) < (bb_tight[2] - bb_tight[0])


def test_optimize_png_quantizes_high_entropy_under_max_kb():
    noisy = _make_noisy_rgba_png(size=(400, 400))
    spec = get_spec("kakao_static")  # 360x360, max 150KB
    res = optimize_for_platform(noisy, "kakao_static", padding_ratio=0.04)

    assert res["within_limit"] is True
    assert res["size_bytes"] <= spec.max_bytes
    assert any(a.startswith("png_quantized:") for a in res["actions"])

    # 양자화 후에도 알파 투명도가 보존되고 validator 를 통과해야 한다
    out = Image.open(io.BytesIO(res["bytes"])).convert("RGBA")
    assert out.getpixel((0, 0))[3] == 0
    assert out.getpixel((180, 180))[3] == 255
    report = validate_image(res["bytes"], spec, filename="noisy.png")
    assert report["passed"] is True


def test_optimize_webp_binary_searches_quality():
    noisy = _make_noisy_rgba_png(size=(400, 400))
    spec = get_spec("kakao_static")  # 360x360, max 150KB
    res = optimize_for_platform(noisy, "kakao_static", output_format="WEBP")

    assert res["format"] == "WEBP"
    assert res["within_limit"] is True
    assert res["size_bytes"] <= spec.max_bytes
    assert any(a.startswith("webp_quality:") for a in res["actions"])

    out = Image.open(io.BytesIO(res["bytes"]))
    assert out.format == "WEBP"
    assert out.size == (360, 360)


def test_optimize_rejects_invalid_inputs():
    valid = make_png()
    with pytest.raises(ValueError, match="알 수 없는 플랫폼"):
        optimize_for_platform(valid, "unknown_platform")
    with pytest.raises(ValueError, match="알 수 없는 kind"):
        optimize_for_platform(valid, "kakao_static", kind="invalid")
    with pytest.raises(ValueError, match="padding_ratio"):
        optimize_for_platform(valid, "kakao_static", padding_ratio=0.5)
    with pytest.raises(ValueError, match="출력 포맷"):
        optimize_for_platform(valid, "kakao_static", output_format="GIF")
    with pytest.raises(InvalidImageError):
        optimize_for_platform(b"", "kakao_static")
    with pytest.raises(InvalidImageError):
        optimize_for_platform(b"not-an-image", "kakao_static")


def test_api_optimize_returns_image_headers_and_passes_validate(client):
    raw_jpg = make_jpeg(size=(640, 480))
    res = client.post(
        "/api/optimize",
        data={"platform": "kakao_static", "kind": "main", "remove_bg": "true"},
        files={"file": ("raw_photo.jpg", raw_jpg, "image/jpeg")},
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert "x-optimize-actions" in res.headers
    assert "edge_bg_removed" in res.headers["x-optimize-actions"]
    assert float(res.headers["x-size-kb"]) > 0
    assert res.headers["x-within-limit"] == "true"
    assert res.headers["x-dimensions"] == "360x360"

    # 보정된 결과를 /api/validate 로 재검수하면 통과해야 한다
    val = client.post(
        "/api/validate",
        data={"platform": "kakao_static"},
        files=[("files", ("raw_photo.png", res.content, "image/png"))],
    )
    assert val.status_code == 200
    assert val.json()["passed"] is True


def test_api_optimize_json_mode_and_webp(client):
    png = make_png(size=(500, 500))
    res_json = client.post(
        "/api/optimize",
        data={"platform": "naver_ogq", "kind": "tab", "response_mode": "json"},
        files={"file": ("emote.png", png, "image/png")},
    )
    assert res_json.status_code == 200
    body = res_json.json()
    assert body["platform"] == "naver_ogq"
    assert body["kind"] == "tab"
    assert (body["width"], body["height"]) == (96, 74)
    assert body["within_limit"] is True
    assert body["preview"].startswith("data:image/png;base64,")

    res_webp = client.post(
        "/api/optimize",
        data={"platform": "telegram", "output_format": "WEBP"},
        files={"file": ("emote.png", png, "image/png")},
    )
    assert res_webp.status_code == 200
    assert res_webp.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(res_webp.content)).format == "WEBP"


def test_api_optimize_rejects_bad_requests(client):
    png = make_png()
    assert client.post(
        "/api/optimize",
        data={"platform": "nope"},
        files={"file": ("a.png", png, "image/png")},
    ).status_code == 400

    assert client.post(
        "/api/optimize",
        data={"platform": "kakao_static", "kind": "bogus"},
        files={"file": ("a.png", png, "image/png")},
    ).status_code == 400

    assert client.post(
        "/api/optimize",
        data={"platform": "kakao_static"},
        files={"file": ("a.txt", b"hello", "text/plain")},
    ).status_code == 400

    assert client.post(
        "/api/optimize",
        data={"platform": "kakao_static"},
        files={"file": ("broken.png", b"corrupt", "image/png")},
    ).status_code == 400

    assert client.post(
        "/api/optimize",
        data={"platform": "kakao_static"},
        files={"file": ("empty.png", b"", "image/png")},
    ).status_code == 400


def test_api_optimize_rate_limit(client):
    png = make_png(size=(128, 128))
    # 최대 42장 풀 팩 일괄 보정 + 재시도를 수용할 수 있도록 120 req/min 까지 허용
    for _ in range(120):
        res = client.post(
            "/api/optimize",
            data={"platform": "slack"},
            files={"file": ("a.png", png, "image/png")},
        )
        assert res.status_code == 200
    res_429 = client.post(
        "/api/optimize",
        data={"platform": "slack"},
        files={"file": ("a.png", png, "image/png")},
    )
    assert res_429.status_code == 429
