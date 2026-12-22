"""emoticon/validator.py 플랫폼 규격 자동 검수기 테스트."""

import struct
import zlib

import pytest
from conftest import make_jpeg, make_png

from emoticon.images import InvalidImageError, process
from emoticon.specs import get_spec
from emoticon.validator import validate_image, validate_pack


def _check_map(report: dict) -> dict[str, dict]:
    return {c["id"]: c for c in report["checks"]}


def test_validate_compliant_processed_image_passes_all():
    spec = get_spec("kakao_static")
    png, filename, _ = process(make_png(), spec, slot=0, remove_bg="off")
    report = validate_image(png, spec, filename=filename)

    assert report["passed"] is True
    assert report["summary"]["failed"] == 0
    assert report["summary"]["warnings"] == 0
    checks = _check_map(report)
    assert checks["format"]["status"] == "pass"
    assert checks["dimensions"]["status"] == "pass"
    assert checks["file_size"]["status"] == "pass"
    assert checks["transparency"]["status"] == "pass"
    assert checks["dpi"]["status"] == "pass"
    assert checks["safety_margin"]["status"] == "pass"


def test_validate_wrong_dimensions_and_jpeg_fail():
    spec = get_spec("naver_ogq")
    jpg = make_jpeg(size=(200, 200))
    report = validate_image(jpg, spec, filename="bad.jpg")

    assert report["passed"] is False
    checks = _check_map(report)
    assert checks["format"]["status"] == "fail"
    assert checks["dimensions"]["status"] == "fail"
    assert checks["transparency"]["status"] == "fail"


def test_validate_opaque_and_empty_alpha_fail():
    spec = get_spec("slack")  # 128x128
    opaque_png = make_png(size=(128, 128), bg=(255, 255, 255, 255))
    rep_opaque = validate_image(opaque_png, spec, filename="opaque.png")
    assert rep_opaque["passed"] is False
    assert _check_map(rep_opaque)["transparency"]["status"] == "fail"

    empty_png = make_png(size=(128, 128), bg=(0, 0, 0, 0), fg=(0, 0, 0, 0))
    rep_empty = validate_image(empty_png, spec, filename="empty.png")
    assert rep_empty["passed"] is False
    assert _check_map(rep_empty)["transparency"]["status"] == "fail"


def test_validate_edge_touching_content_warns_safety_margin():
    spec = get_spec("slack")
    # 캔버스 끝(0,0 ~ 128,128)에 닿는 도형 + DPI 없음
    png = make_png(size=(128, 128), box=(0, 0, 128, 128), dpi=None)
    report = validate_image(png, spec, filename="tight.png")
    checks = _check_map(report)
    assert checks["safety_margin"]["status"] == "warn"
    assert checks["dpi"]["status"] == "warn"


def test_validate_corrupted_bytes_raises():
    spec = get_spec("kakao_static")
    with pytest.raises(InvalidImageError):
        validate_image(b"not-an-image", spec)


def _png_header_only(width: int, height: int) -> bytes:
    """실제 픽셀 할당 없이 IHDR 헤더만 가진 최소 PNG 바이트 생성."""
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF
    ihdr_chunk = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", ihdr_crc)
    iend_crc = zlib.crc32(b"IEND") & 0xFFFFFFFF
    iend_chunk = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", iend_crc)
    return b"\x89PNG\r\n\x1a\n" + ihdr_chunk + iend_chunk


def test_validate_rejects_oversized_pixel_bomb_before_load():
    spec = get_spec("kakao_static")
    # 7000×7000 = 49,000,000px (> MAX_IMAGE_PIXELS 40,000,000, Pillow 기본 89M 미만)
    bomb_png = _png_header_only(7000, 7000)
    with pytest.raises(InvalidImageError, match="허용 범위"):
        validate_image(bomb_png, spec, filename="bomb.png")


def test_validate_pack_count_and_summary():
    spec = get_spec("telegram")  # count=8
    good_png, _, _ = process(make_png(), spec, slot=0, remove_bg="off")
    bad_png = make_png(size=(100, 100))

    rep_partial = validate_pack([("01.png", good_png), ("02.png", bad_png)], spec)
    assert rep_partial["passed"] is False
    assert rep_partial["count_check"]["status"] == "warn"
    assert rep_partial["summary"]["passed_files"] == 1
    assert rep_partial["summary"]["failed_files"] == 1

    rep_full = validate_pack([(f"{i + 1:02d}.png", good_png) for i in range(spec.count)], spec)
    assert rep_full["passed"] is True
    assert rep_full["count_check"]["status"] == "pass"
    assert rep_full["summary"]["passed_files"] == spec.count
