"""업로드된 생성 이미지 → 플랫폼 규격 개별 PNG → ZIP.

모든 픽셀 규격 값은 specs.Spec 에서만 온다(이 파일엔 하드코딩된 규격 숫자 없음).
파이프라인: (배경제거?) → 알파 트림 → contain-리사이즈 → 중앙 투명 패딩 → (흰 테두리?) → dpi → 네이밍.
추가 기능:
- add_outline: 캐릭터 실루엣에 스티커용 외곽선(흰 테두리). (참고: 동동작가 PNG Outline)
- split_sheet: 여러 이모티콘이 한 장에 담긴 그리드 시트를 개별 컷으로 분리. (참고: 동동작가 Cutter)
main/tab 는 대표 슬롯 PNG를 같은 render() 로 다시 그려 만든다(별도 코드경로 없음).
"""

import io
import math
import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError

from .specs import Spec

# 디컴프레션 폭탄(거대 이미지 OOM) 방지 상한
MAX_IMAGE_PIXELS = 40_000_000  # ~6324×6324
_MAX_PIXELS = MAX_IMAGE_PIXELS
_MAX_GRID_DIM = 20


class InvalidImageError(ValueError):
    """손상되었거나 지원하지 않는 이미지 바이트."""


def open_image(raw_bytes: bytes) -> Image.Image:
    """바이트 → EXIF 방향 보정된 PIL Image. 손상/초과 픽셀 시 InvalidImageError."""
    if not raw_bytes:
        raise InvalidImageError("빈 이미지 파일입니다.")
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            w, h = opened.size
            if w <= 0 or h <= 0 or (w * h) > MAX_IMAGE_PIXELS:
                raise InvalidImageError(f"이미지 해상도가 허용 범위(최대 {MAX_IMAGE_PIXELS:,}px)를 초과합니다.")
            opened.load()
            img = ImageOps.exif_transpose(opened)
            return img.copy()
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as e:
        raise InvalidImageError("손상되었거나 올바르지 않은 이미지 파일입니다.") from e


def _open_rgba(raw_bytes: bytes) -> Image.Image:
    return open_image(raw_bytes).convert("RGBA")


# --- 배경 제거 (rembg, 선택 의존성 — 지연 임포트) -----------------------------
def _rembg_remove(img: Image.Image) -> Image.Image:
    from rembg import remove  # 무거운 선택 의존성. 없으면 ImportError → 호출부에서 처리
    out = remove(img)  # PIL 입력 → PIL 반환(버전에 따라 다르면 아래 assert 에서 걸림)
    assert isinstance(out, Image.Image)
    return out.convert("RGBA")


def _corners_uniform(img: Image.Image, tol: int = 24) -> bool:
    """네 코너 색이 서로 비슷하면 솔리드/단색 배경으로 간주."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    cs = [rgb.getpixel((0, 0)), rgb.getpixel((w - 1, 0)),
          rgb.getpixel((0, h - 1)), rgb.getpixel((w - 1, h - 1))]
    return max(abs(a[i] - b[i]) for a in cs for b in cs for i in range(3)) <= tol


def _edge_bg_remove(img: Image.Image, thresh: int = 60) -> Image.Image:
    """가장자리에서 연결된 배경색만 투명 처리 — 내부(텍스트·선) 픽셀은 원본 그대로 보존.
    솔리드/단색 배경 이모티콘에 적합하며 rembg(AI)·numpy 없이 순수 Pillow로 동작해 텍스트를 깨뜨리지 않는다."""
    img = img.convert("RGBA")
    w, h = img.size
    work = img.convert("RGB")
    sent = (1, 254, 2)  # 이미지에 거의 없는 센티넬 색으로 배경 영역만 칠함
    for seed in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        ImageDraw.floodfill(work, seed, sent, thresh=thresh)
    diff = ImageChops.difference(work, Image.new("RGB", (w, h), sent))
    r, g, b = diff.split()
    any_diff = ImageChops.lighter(ImageChops.lighter(r, g), b)
    keep_mask = any_diff.point(lambda v: 255 if v > 0 else 0)
    out = img.copy()
    out.putalpha(ImageChops.darker(img.getchannel("A"), keep_mask))
    return out


def _has_alpha(img: Image.Image) -> bool:
    if img.mode != "RGBA":
        return False
    lo = img.getchannel("A").getextrema()[0]
    return lo < 255


def prepare(raw_bytes: bytes, remove_bg: str = "auto") -> tuple[Image.Image, list[str]]:
    """열기(EXIF 보정) → (필요시) 배경 제거 → 콘텐츠(알파) 기준 트림. 트림된 RGBA 반환."""
    warnings: list[str] = []
    img = _open_rgba(raw_bytes)

    has_alpha = _has_alpha(img)
    want_remove = remove_bg == "on" or (remove_bg == "auto" and not has_alpha)
    if want_remove:
        try:
            if _corners_uniform(img):
                img = _edge_bg_remove(img)   # 솔리드 배경 → 원본 픽셀 보존, 연결된 배경만 투명(텍스트 안 깨짐)
            else:
                img = _rembg_remove(img)     # 복잡한 배경 → AI 세그멘테이션
            has_alpha = True
        except ImportError:
            if remove_bg == "on":
                warnings.append("rembg 미설치 — 복잡한 배경은 제거하지 못했습니다. (단색 배경은 자동 제거됩니다)")
        except Exception:
            warnings.append("배경 제거에 실패해 원본을 그대로 사용합니다.")

    bbox = img.getchannel("A").getbbox() if _has_alpha(img) else img.getbbox()
    if bbox:
        img = img.crop(bbox)
    if not has_alpha:
        warnings.append("업로드 이미지에 투명 배경이 없어 배경이 남을 수 있습니다.")
    return img, warnings


def add_outline(canvas: Image.Image, px: int, color=(255, 255, 255, 255)) -> Image.Image:
    """캔버스 RGBA 의 불투명 영역에 두께 px 외곽선(기본 흰색)을 캐릭터 아래로 깐다."""
    if px <= 0:
        return canvas
    px = min(px, 40)
    alpha = canvas.getchannel("A")
    dilated = alpha.filter(ImageFilter.MaxFilter(px * 2 + 1))  # 실루엣 확장(사각 커널, 스티커엔 충분)
    border = Image.new("RGBA", canvas.size, color)
    border.putalpha(dilated)
    return Image.alpha_composite(border, canvas)  # 원본을 테두리 위에 합성


def render(img: Image.Image, size: tuple[int, int], margin: float, dpi: int,
           max_bytes: int | None = None, outline_px: int = 0) -> tuple[bytes, list[str]]:
    """트림된 RGBA → 정확한 캔버스 크기 PNG(중앙·여백·테두리·dpi). 필요시 용량 최적화."""
    warnings: list[str] = []
    cw, ch = size
    w, h = img.size
    # 외곽선 두께만큼 여백을 더 확보(테두리가 잘리지 않게)
    eff_margin = margin * (1 - min(0.25, (outline_px * 2) / min(cw, ch))) if outline_px else margin
    scale = min(cw * eff_margin / w, ch * eff_margin / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    canvas.paste(resized, ((cw - nw) // 2, (ch - nh) // 2), resized)
    if outline_px:
        canvas = add_outline(canvas, outline_px)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG", dpi=(dpi, dpi))
    data = buf.getvalue()
    if max_bytes and len(data) > max_bytes:
        buf = io.BytesIO()
        canvas.save(buf, format="PNG", dpi=(dpi, dpi), optimize=True)
        data = buf.getvalue()
        if len(data) > max_bytes:
            warnings.append(f"파일이 {len(data)//1024}KB로 제한({max_bytes//1024}KB)을 초과합니다.")
    return data, warnings


def process(raw_bytes: bytes, spec: Spec, slot: int, remove_bg: str = "auto",
            outline_px: int = 0) -> tuple[bytes, str, list[str]]:
    """생성 이미지 1장 → (규격 PNG bytes, 파일명, 경고들)."""
    img, w1 = prepare(raw_bytes, remove_bg)
    data, w2 = render(img, spec.canvas, spec.margin, spec.dpi, spec.max_bytes, outline_px)
    filename = spec.naming.format(i=slot + 1)
    return data, filename, w1 + w2


def process_original(raw_bytes: bytes, slot: int, remove_bg: str = "auto",
                     outline_px: int = 0) -> tuple[bytes, str, list[str]]:
    """리사이즈 없이 원본 크기 유지 가공(배경제거/흰테두리 도구용). 트림된 콘텐츠 크기로 출력."""
    img, warns = prepare(raw_bytes, remove_bg)
    if outline_px:
        pad = min(outline_px, 40) + 2  # 테두리가 잘리지 않게 여백 확보
        canvas = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
        canvas.paste(img, (pad, pad), img)
        img = add_outline(canvas, outline_px)
    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(72, 72))
    return buf.getvalue(), f"{slot + 1:02d}.png", warns


# --- 움직이는 변환: 정적 이미지 → 모션 프리셋 반복 애니메이션 -------------------
MOTIONS = {
    "bounce": "통통 튀기", "shake": "좌우 흔들", "pulse": "두근두근",
    "spin": "빙글 회전", "wobble": "살랑살랑", "fade": "깜빡깜빡",
}


def animate(raw_bytes: bytes, motion: str = "bounce", size: tuple[int, int] = (360, 360),
            frames: int = 16, duration: int = 80, loop: int = 0, remove_bg: str = "off",
            pingpong: bool = False) -> bytes:
    """정적 이미지 → 모션 프리셋을 입힌 반복 애니메이션 WebP bytes.
    카톡 움직이는(360×360·≤24프레임) 등에 맞춰 캔버스·프레임 조절. loop=0 은 무한 반복."""
    img, _ = prepare(raw_bytes, remove_bg)  # 트림된 RGBA
    cw, ch = size
    frames = max(2, min(frames, 24))  # 카톡 상한 24프레임
    gen_frames = max(2, min(frames // 2 + 1, 13)) if pingpong else frames
    w, h = img.size
    scale = min(cw * 0.72 / w, ch * 0.72 / h)  # 모션 여유 공간 확보
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    base = img.resize((nw, nh), Image.Resampling.LANCZOS)
    ox, oy = (cw - nw) // 2, (ch - nh) // 2

    out = []
    for k in range(gen_frames):
        t = k / (gen_frames - 1) if (pingpong and gen_frames > 1) else k / gen_frames  # 0..1
        f = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        if motion == "shake":
            f.alpha_composite(base, (ox + round(math.sin(t * 4 * math.pi) * cw * 0.05), oy))
        elif motion == "pulse":
            s = 1 + math.sin(t * 2 * math.pi) * 0.08
            pw, ph = max(1, round(nw * s)), max(1, round(nh * s))
            f.alpha_composite(base.resize((pw, ph), Image.Resampling.LANCZOS), ((cw - pw) // 2, (ch - ph) // 2))
        elif motion == "spin":
            r = base.rotate(t * 360, resample=Image.Resampling.BICUBIC, expand=True)
            f.alpha_composite(r, ((cw - r.width) // 2, (ch - r.height) // 2))
        elif motion == "wobble":
            r = base.rotate(math.sin(t * 2 * math.pi) * 9, resample=Image.Resampling.BICUBIC, expand=True)
            f.alpha_composite(r, ((cw - r.width) // 2, (ch - r.height) // 2))
        elif motion == "fade":
            a = 0.35 + 0.65 * abs(math.sin(t * math.pi))
            r = base.copy()
            r.putalpha(base.getchannel("A").point(lambda p, factor=a: int(p * factor)))
            f.alpha_composite(r, (ox, oy))
        else:  # bounce (기본)
            f.alpha_composite(base, (ox, oy + round(-abs(math.sin(t * 2 * math.pi)) * ch * 0.10)))
        out.append(f)

    if pingpong and len(out) > 2:
        out = (out + out[-2:0:-1])[:24]

    buf = io.BytesIO()
    out[0].save(buf, format="WEBP", save_all=True, append_images=out[1:],
                duration=duration, loop=max(0, int(loop)), disposal=2, lossless=True)
    return buf.getvalue()


# --- 인스타툰 캐러셀 합성 (업로드 컷 → 4:5 슬라이드) --------------------------
def _slide_png(slide: Image.Image) -> bytes:
    buf = io.BytesIO()
    slide.convert("RGB").save(buf, format="PNG")  # 흰 배경 확정(투명 X)
    return buf.getvalue()


def _fit_into(img: Image.Image, bw: int, bh: int) -> tuple[Image.Image, int, int]:
    """잘림 없이 bw×bh 안에 맞춤(contain). (리사이즈된 이미지, w, h) 반환."""
    scale = min(bw / img.width, bh / img.height)
    nw, nh = max(1, round(img.width * scale)), max(1, round(img.height * scale))
    return img.resize((nw, nh), Image.Resampling.LANCZOS), nw, nh


def _bubble_guide(draw, x0: int, y0: int, w: int, h: int) -> None:
    """말풍선 '자리' 가이드(빈 외곽선만, 텍스트 자동삽입 없음)."""
    m = round(w * 0.08)
    draw.rounded_rectangle([x0 + m, y0 + m, x0 + w - m, y0 + m + round(h * 0.15)],
                           radius=max(12, round(w * 0.025)), outline=(150, 150, 150, 180),
                           width=max(2, round(w / 360)))


def compose_carousel(items: list[bytes], canvas: tuple[int, int] = (1080, 1350),
                     bubble: bool = True, layout: str = "single") -> list[bytes]:
    """업로드된 컷 이미지들 → 인스타 4:5(1080×1350) 슬라이드 PNG 리스트.
    layout="single": 한 슬라이드에 1컷. layout="grid4": 2×2로 4컷씩 묶어 슬라이드 수를 줄임.
    흰 배경 contain-fit + (옵션) 컷마다 말풍선 '자리' 가이드."""
    from PIL import ImageDraw
    cw, ch = canvas
    prepared = [prepare(raw, remove_bg="off")[0] for raw in items]  # 트림된 RGBA
    out: list[bytes] = []

    if layout == "grid4":
        gut = round(cw * 0.03)
        cellw, cellh = (cw - 3 * gut) // 2, (ch - 3 * gut) // 2  # 여백 포함 2×2
        for base in range(0, len(prepared), 4):
            slide = Image.new("RGBA", (cw, ch), (255, 255, 255, 255))
            draw = ImageDraw.Draw(slide)
            for idx, img in enumerate(prepared[base:base + 4]):
                x0 = gut + (idx % 2) * (cellw + gut)
                y0 = gut + (idx // 2) * (cellh + gut)
                fitted, nw, nh = _fit_into(img, cellw, cellh)
                slide.alpha_composite(fitted, (x0 + (cellw - nw) // 2, y0 + (cellh - nh) // 2))
                if bubble:
                    _bubble_guide(draw, x0, y0, cellw, cellh)
            out.append(_slide_png(slide))
    else:  # single
        for img in prepared:
            slide = Image.new("RGBA", (cw, ch), (255, 255, 255, 255))
            fitted, nw, nh = _fit_into(img, cw, ch)
            slide.alpha_composite(fitted, ((cw - nw) // 2, (ch - nh) // 2))
            if bubble:
                _bubble_guide(ImageDraw.Draw(slide), 0, 0, cw, ch)
            out.append(_slide_png(slide))
    return out


# --- 그리드 시트 분리 (여러 이모티콘이 한 장에) -------------------------------
def _bands(mask: list[bool]) -> list[tuple[int, int]]:
    """True 가 연속된 구간 [(start,end), ...] 반환."""
    bands, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            bands.append((start, i))
            start = None
    if start is not None:
        bands.append((start, len(mask)))
    return bands


def _proj_bands(alpha: Image.Image, box: tuple[int, int, int, int], axis: str, thresh: int = 8):
    """box 영역에서 axis('y'=행, 'x'=열) 방향 불투명 밴드 구간(원본 좌표) 반환."""
    x0, y0, x1, y1 = box
    if axis == "y":
        line_max = [alpha.crop((x0, y, x1, y + 1)).getextrema()[1] for y in range(y0, y1)]
        return [(y0 + s, y0 + e) for s, e in _bands([m > thresh for m in line_max])]
    line_max = [alpha.crop((x, y0, x + 1, y1)).getextrema()[1] for x in range(x0, x1)]
    return [(x0 + s, x0 + e) for s, e in _bands([m > thresh for m in line_max])]


def split_sheet(raw_bytes: bytes, rows: int | None = None, cols: int | None = None,
                min_cell: int = 24) -> list[bytes]:
    """한 장의 그리드 시트 → 개별 컷 PNG bytes 리스트(읽기 순서: 좌→우, 위→아래).

    rows·cols 지정 시 균등 분할, 미지정 시 투명 거터(gutter)로 자동 분리.
    각 컷은 알파 기준으로 트림한다. min_cell 보다 작은 조각은 노이즈로 버린다.
    """
    if rows is not None and (rows < 1 or rows > _MAX_GRID_DIM):
        raise ValueError(f"rows 는 1~{_MAX_GRID_DIM} 사이여야 합니다.")
    if cols is not None and (cols < 1 or cols > _MAX_GRID_DIM):
        raise ValueError(f"cols 는 1~{_MAX_GRID_DIM} 사이여야 합니다.")
    img = _open_rgba(raw_bytes)
    W, H = img.size
    cells: list[bytes] = []

    def _emit(cell: Image.Image):
        bb = cell.getchannel("A").getbbox()
        if bb:
            cell = cell.crop(bb)
        if cell.width >= min_cell and cell.height >= min_cell:
            b = io.BytesIO()
            cell.save(b, format="PNG")
            cells.append(b.getvalue())

    if rows and cols:
        for r in range(rows):
            for c in range(cols):
                box = (round(c * W / cols), round(r * H / rows),
                       round((c + 1) * W / cols), round((r + 1) * H / rows))
                _emit(img.crop(box))
        return cells

    # 자동: 행 밴드 → 각 밴드 안에서 열 밴드
    alpha = img.getchannel("A")
    if alpha.getextrema()[0] == 255:
        raise ValueError("자동 분리는 투명 배경이 필요합니다. 행/열을 직접 지정하거나 투명 PNG를 올리세요.")
    for (y0, y1) in _proj_bands(alpha, (0, 0, W, H), "y"):
        for (x0, x1) in _proj_bands(alpha, (0, y0, W, y1), "x"):
            _emit(img.crop((x0, y0, x1, y1)))
    return cells


# --- ZIP 패키징 (stdlib zipfile) ----------------------------------------------
def _safe_zip_name(name: str) -> str:
    """ZIP 슬립(경로 탈출) 방지용 안전한 단일 파일명 추출."""
    base = Path(name.replace("\\", "/")).name
    if not base or base in (".", ".."):
        raise ValueError(f"올바르지 않은 파일명입니다: {name!r}")
    return base


def build_zip(spec: Spec | None, files: dict[str, bytes], main_source: bytes | None = None) -> bytes:
    """files: {파일명: PNG bytes}. spec=None 이면 원본 모드(대표/탭·체크리스트 없이 파일만)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(_safe_zip_name(name), files[name])
        if spec is not None and main_source and (spec.main or spec.tab):
            src, _ = prepare(main_source, remove_bg="off")  # 이미 투명 규격 PNG → 트림만
            if spec.main:
                data, _ = render(src, spec.main, spec.margin, spec.dpi)
                z.writestr("main.png", data)
            if spec.tab:
                data, _ = render(src, spec.tab, spec.margin, spec.dpi)
                z.writestr("tab.png", data)
    return buf.getvalue()  # 제출 체크리스트는 앱의 '검수' 페이지에서 표시(ZIP에 txt 미포함)


if __name__ == "__main__":
    # API 없이 파이프라인 자체검증 — 합성 이미지로 규격/알파/dpi/네이밍/용량/외곽선/분리/ZIP 확인
    from PIL import ImageDraw

    from .specs import PLATFORMS, get_spec

    def _blob(size=(500, 400), pos=(60, 40, 300, 280), bg=None) -> bytes:
        im = Image.new("RGBA", size, (bg or (0, 0, 0, 0)))
        ImageDraw.Draw(im).ellipse(list(pos), fill=(230, 120, 90, 255))
        b = io.BytesIO()
        im.save(b, format="PNG")
        return b.getvalue()

    transparent_png = _blob()
    for key, spec in PLATFORMS.items():
        data, name, warns = process(transparent_png, spec, slot=6, remove_bg="off")
        out = Image.open(io.BytesIO(data))
        assert out.size == spec.canvas, f"{key}: {out.size} != {spec.canvas}"
        assert out.mode == "RGBA" and _has_alpha(out), f"{key}: 투명 알파 없음"
        assert round(out.info.get("dpi", (0, 0))[0]) == spec.dpi, f"{key}: dpi 불일치"
        assert name == "07.png", f"{key}: 네이밍 {name}"
        if spec.max_bytes:
            assert len(data) <= spec.max_bytes, f"{key}: {len(data)} > {spec.max_bytes}"
        assert out.getchannel("A").getextrema()[1] == 255

    # 외곽선: 흰 테두리를 넣으면 반투명 경계 픽셀이 늘어난다(불투명 면적 증가)
    plain, _, _ = process(transparent_png, get_spec("kakao_static"), 0, "off", outline_px=0)
    lined, _, _ = process(transparent_png, get_spec("kakao_static"), 0, "off", outline_px=8)
    a_plain = sum(Image.open(io.BytesIO(plain)).getchannel("A").histogram()[1:])
    a_lined = sum(Image.open(io.BytesIO(lined)).getchannel("A").histogram()[1:])
    assert a_lined > a_plain, "외곽선이 불투명 영역을 넓혀야 한다"

    # 시트 분리: 3×2 그리드(투명 거터) → 6컷, 균등분할도 6컷
    sheet = Image.new("RGBA", (620, 420), (0, 0, 0, 0))
    d = ImageDraw.Draw(sheet)
    for r in range(2):
        for c in range(3):
            x, y = 20 + c * 200, 20 + r * 200
            d.ellipse([x, y, x + 160, y + 160], fill=(90, 160, 230, 255))
    sb = io.BytesIO()
    sheet.save(sb, format="PNG")
    sheet_bytes = sb.getvalue()
    assert len(split_sheet(sheet_bytes)) == 6, "자동 분리 6컷"
    assert len(split_sheet(sheet_bytes, rows=2, cols=3)) == 6, "균등 분할 6컷"

    # ZIP: OGQ main/tab 파생 (체크리스트 txt는 미포함 — 검수 페이지에서 표시)
    spec = get_spec("naver_ogq")
    files = {}
    for i in range(spec.count):
        dd, n, _ = process(transparent_png, spec, slot=i, remove_bg="off")
        files[n] = dd
    zbytes = build_zip(spec, files, main_source=files["01.png"])
    with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
        names = z.namelist()
        assert len([n for n in names if n[0].isdigit()]) == spec.count
        assert "main.png" in names and "tab.png" in names
        assert not any(n.endswith(".txt") for n in names), "ZIP에 txt(체크리스트)가 없어야 함"
        assert Image.open(io.BytesIO(z.read("main.png"))).size == spec.main

    # 원본 모드: 리사이즈 없이 트림 크기 유지(+테두리만 여백 추가), spec 없는 ZIP
    od, oname, _ = process_original(transparent_png, slot=2, remove_bg="off", outline_px=0)
    oimg = Image.open(io.BytesIO(od))
    assert oname == "03.png" and oimg.mode == "RGBA"
    assert max(oimg.size) < 500, "원본 모드는 트림만 — 캔버스로 안 키움"
    od2, _, _ = process_original(transparent_png, 0, "off", outline_px=6)
    assert Image.open(io.BytesIO(od2)).size[0] > oimg.size[0], "테두리는 여백을 더한다"
    zbytes2 = build_zip(None, {"01.png": od, "02.png": od2})
    with zipfile.ZipFile(io.BytesIO(zbytes2)) as z:
        assert set(z.namelist()) == {"01.png", "02.png"}  # 원본 모드: 파일만
    # 움직이는 변환: 모션 애니메이션 WebP 생성
    wb = animate(transparent_png, "bounce", size=(180, 180), frames=8, duration=80)
    anim = Image.open(io.BytesIO(wb))
    assert anim.format == "WEBP" and getattr(anim, "n_frames", 1) == 8 and anim.size == (180, 180)
    for mo in MOTIONS:
        assert len(animate(transparent_png, mo, size=(180, 180), frames=4)) > 100, mo

    # 인스타툰 캐러셀: single=컷당 1슬라이드, grid4=4컷당 1슬라이드, 모두 1080×1350 흰배경
    cut = _blob(bg=(255, 255, 255, 255))
    single = compose_carousel([cut, cut, cut], layout="single")
    assert len(single) == 3 and Image.open(io.BytesIO(single[0])).size == (1080, 1350)
    assert Image.open(io.BytesIO(single[0])).mode == "RGB"
    grid = compose_carousel([cut] * 5, layout="grid4")  # 5컷 → ceil(5/4)=2슬라이드
    assert len(grid) == 2, f"grid4 5컷 → 2슬라이드, got {len(grid)}"
    assert Image.open(io.BytesIO(grid[0])).size == (1080, 1350)
    sq = compose_carousel([cut, cut], layout="single", canvas=(1080, 1080))  # 1:1 정사각
    assert Image.open(io.BytesIO(sq[0])).size == (1080, 1080)

    # 솔리드 배경 제거: 흰 배경만 투명, 내부(다크 사각=텍스트 대역) 픽셀은 원본 보존
    wt = Image.new("RGBA", (60, 60), (255, 255, 255, 255))
    ImageDraw.Draw(wt).rectangle([22, 22, 38, 38], fill=(20, 20, 20, 255))
    assert _corners_uniform(wt)
    rem = _edge_bg_remove(wt)
    assert rem.getpixel((0, 0))[3] == 0, "코너 배경은 투명해야"
    assert rem.getpixel((30, 30)) == (20, 20, 20, 255), "내부 텍스트 픽셀은 원본 그대로 보존"
    print("images self-check OK")
