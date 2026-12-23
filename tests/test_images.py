"""emoticon/images.py 이미지 처리·배경제거·EXIF·모션·그리드·ZIP 테스트."""

import io
import zipfile

import pytest
from conftest import make_png
from PIL import Image, ImageDraw

from emoticon.images import (
    MOTIONS,
    InvalidImageError,
    _corners_uniform,
    _edge_bg_remove,
    _has_alpha,
    animate,
    build_zip,
    compose_carousel,
    open_image,
    prepare,
    process,
    process_original,
    split_sheet,
)
from emoticon.specs import PLATFORMS, get_spec


def test_open_image_invalid_and_empty():
    with pytest.raises(InvalidImageError):
        open_image(b"")
    with pytest.raises(InvalidImageError):
        open_image(b"not-a-valid-image-bytes")


def test_open_image_exif_orientation_transpose():
    # 가로 120×세로 60 이미지에 EXIF Orientation=6(90도 시계 회전) 태깅 → 60×120으로 보정돼야 함
    im = Image.new("RGB", (120, 60), (200, 100, 50))
    exif = im.getexif()
    exif[274] = 6  # Orientation tag: Rotate 90 CW
    buf = io.BytesIO()
    im.save(buf, format="JPEG", exif=exif)
    opened = open_image(buf.getvalue())
    assert opened.size == (60, 120)


def test_solid_bg_removal_preserves_internal_text():
    # 흰 배경 + 중앙 어두운 사각형(텍스트 대역)
    im = Image.new("RGBA", (80, 80), (255, 255, 255, 255))
    ImageDraw.Draw(im).rectangle([25, 25, 55, 55], fill=(20, 20, 20, 255))
    assert _corners_uniform(im)

    removed = _edge_bg_remove(im)
    assert removed.getpixel((0, 0))[3] == 0
    assert removed.getpixel((79, 79))[3] == 0
    assert removed.getpixel((40, 40)) == (20, 20, 20, 255)

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    prepped, warns = prepare(buf.getvalue(), remove_bg="auto")
    assert _has_alpha(prepped) or prepped.size == (31, 31)
    assert not warns


@pytest.mark.parametrize("key", list(PLATFORMS.keys()))
def test_process_all_platforms(key):
    spec = get_spec(key)
    raw = make_png()
    data, name, warns = process(raw, spec, slot=6, remove_bg="off")
    out = Image.open(io.BytesIO(data))
    assert out.size == spec.canvas
    assert out.mode == "RGBA"
    assert _has_alpha(out)
    assert round(out.info.get("dpi", (0, 0))[0]) == spec.dpi
    assert name == "07.png"
    assert not warns
    if spec.max_bytes:
        assert len(data) <= spec.max_bytes


def test_outline_increases_opaque_area():
    raw = make_png()
    spec = get_spec("kakao_static")
    plain, _, _ = process(raw, spec, 0, remove_bg="off", outline_px=0)
    lined, _, _ = process(raw, spec, 0, remove_bg="off", outline_px=8)
    a_plain = sum(Image.open(io.BytesIO(plain)).getchannel("A").histogram()[1:])
    a_lined = sum(Image.open(io.BytesIO(lined)).getchannel("A").histogram()[1:])
    assert a_lined > a_plain


def test_process_original_trims_and_pads_outline():
    raw = make_png(size=(500, 400), box=(60, 40, 300, 280))
    od, name, _ = process_original(raw, slot=2, remove_bg="off", outline_px=0)
    oimg = Image.open(io.BytesIO(od))
    assert name == "03.png"
    assert max(oimg.size) < 500

    od2, _, _ = process_original(raw, slot=0, remove_bg="off", outline_px=6)
    assert Image.open(io.BytesIO(od2)).size[0] > oimg.size[0]


@pytest.mark.parametrize("motion", list(MOTIONS.keys()))
def test_animate_all_motions(motion):
    # 비대칭 도형(회전/흔들림 시 프레임 중복 방지)
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([40, 40, 160, 160], fill=(230, 120, 90, 255))
    d.rectangle([110, 60, 145, 95], fill=(30, 30, 30, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    wb = animate(buf.getvalue(), motion=motion, size=(180, 180), frames=8, duration=80)
    anim = Image.open(io.BytesIO(wb))
    assert anim.format == "WEBP"
    assert anim.size == (180, 180)
    assert getattr(anim, "is_animated", False) is True
    assert 2 <= getattr(anim, "n_frames", 1) <= 8


def test_animate_loop_and_pingpong_options():
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([40, 40, 160, 160], fill=(230, 120, 90, 255))
    d.rectangle([110, 60, 145, 95], fill=(30, 30, 30, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")

    wb = animate(buf.getvalue(), motion="bounce", size=(180, 180), frames=16, duration=62, loop=1, pingpong=True)
    anim = Image.open(io.BytesIO(wb))
    assert anim.format == "WEBP"
    assert anim.size == (180, 180)
    assert getattr(anim, "is_animated", False) is True
    assert 2 <= getattr(anim, "n_frames", 1) <= 24
    assert anim.info.get("loop") == 1


def test_split_sheet_auto_and_grid():
    sheet = Image.new("RGBA", (620, 420), (0, 0, 0, 0))
    d = ImageDraw.Draw(sheet)
    for r in range(2):
        for c in range(3):
            x, y = 20 + c * 200, 20 + r * 200
            d.ellipse([x, y, x + 160, y + 160], fill=(90, 160, 230, 255))
    buf = io.BytesIO()
    sheet.save(buf, format="PNG")
    raw = buf.getvalue()

    assert len(split_sheet(raw)) == 6
    assert len(split_sheet(raw, rows=2, cols=3)) == 6

    # 불투명 시트 자동 분리 → ValueError
    opaque = make_png(bg=(255, 255, 255, 255))
    with pytest.raises(ValueError, match="투명 배경"):
        split_sheet(opaque)

    # 범위 초과 rows/cols → ValueError
    with pytest.raises(ValueError):
        split_sheet(raw, rows=99, cols=2)


def test_compose_carousel_single_and_grid4():
    cut = make_png(bg=(255, 255, 255, 255))
    single = compose_carousel([cut, cut, cut], layout="single")
    assert len(single) == 3
    img0 = Image.open(io.BytesIO(single[0]))
    assert img0.size == (1080, 1350) and img0.mode == "RGB"

    grid = compose_carousel([cut] * 5, layout="grid4")
    assert len(grid) == 2
    assert Image.open(io.BytesIO(grid[0])).size == (1080, 1350)


def test_build_zip_and_filename_sanitization():
    spec = get_spec("naver_ogq")
    png, name, _ = process(make_png(), spec, slot=0, remove_bg="off")
    zbytes = build_zip(spec, {"../01.png": png}, main_source=png)
    with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
        names = set(z.namelist())
        assert "01.png" in names
        assert "../01.png" not in names
        assert "main.png" in names and "tab.png" in names
        assert Image.open(io.BytesIO(z.read("main.png"))).size == spec.main
        assert Image.open(io.BytesIO(z.read("tab.png"))).size == spec.tab
        assert not any(n.endswith(".txt") for n in names)

    z_orig = build_zip(None, {name: png})
    with zipfile.ZipFile(io.BytesIO(z_orig)) as z:
        assert set(z.namelist()) == {"01.png"}
