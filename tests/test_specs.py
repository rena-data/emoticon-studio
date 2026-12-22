"""emoticon/specs.py 플랫폼 규격 단일 소스 무결성 테스트."""

import pytest

from emoticon.specs import PLATFORMS, Spec, get_spec, spec_sheet


def test_required_platforms_exist():
    expected = {
        "naver_ogq",
        "kakao_static",
        "kakao_animated",
        "mini_static",
        "kakao_big",
        "telegram",
        "slack",
        "line_sticker",
        "line_emoji",
        "canva",
    }
    assert expected <= set(PLATFORMS)


@pytest.mark.parametrize(
    ("key", "count", "canvas", "max_bytes"),
    [
        ("naver_ogq", 24, (740, 640), 1024 * 1024),
        ("kakao_static", 32, (360, 360), 150 * 1024),
        ("kakao_animated", 24, (360, 360), None),
        ("mini_static", 42, (180, 180), 100 * 1024),
        ("kakao_big", 16, (540, 540), 1024 * 1024),
        ("telegram", 8, (512, 512), 512 * 1024),
        ("slack", 12, (128, 128), 128 * 1024),
        ("line_sticker", 24, (370, 320), 1024 * 1024),
        ("line_emoji", 24, (180, 180), 1024 * 1024),
        ("canva", 24, (1080, 1080), None),
    ],
)
def test_platform_spec_invariants(key, count, canvas, max_bytes):
    spec = get_spec(key)
    assert isinstance(spec, Spec)
    assert spec.key == key
    assert spec.count == count
    assert spec.canvas == canvas
    assert spec.max_bytes == max_bytes
    assert spec.dpi >= 72
    assert 0.5 <= spec.margin <= 1.0
    assert spec.naming.format(i=7) == "07.png"


def test_get_spec_unknown_raises():
    with pytest.raises(ValueError, match="알 수 없는 플랫폼"):
        get_spec("nonexistent_platform")


def test_spec_sheet_formatting():
    ogq = spec_sheet(get_spec("naver_ogq"))
    assert ogq["canvas"] == "740×640px"
    assert ogq["main"] == "240×240px"
    assert ogq["tab"] == "96×74px"
    assert ogq["max_size"] == "1024KB/장"

    canva = spec_sheet(get_spec("canva"))
    assert "main" not in canva
    assert "tab" not in canva
    assert "max_size" not in canva
