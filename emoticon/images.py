"""업로드된 생성 이미지 → 플랫폼 규격 개별 PNG → ZIP.

모든 픽셀 규격 값은 specs.Spec 에서만 온다(이 파일엔 하드코딩된 규격 숫자 없음).
파이프라인: (배경제거?) → 알파 트림 → contain-리사이즈 → 중앙 투명 패딩 → (흰 테두리?) → dpi → 네이밍.
추가 기능:
- add_outline: 캐릭터 실루엣에 스티커용 외곽선(흰 테두리). (참고: 동동작가 PNG Outline)
- split_sheet: 여러 이모티콘이 한 장에 담긴 그리드 시트를 개별 컷으로 분리. (참고: 동동작가 Cutter)
main/tab 는 대표 슬롯 PNG를 같은 render() 로 다시 그려 만든다(별도 코드경로 없음).
"""

import io
import zipfile

from PIL import Image, ImageFilter

from .specs import Spec


# --- 배경 제거 (rembg, 선택 의존성 — 지연 임포트) -----------------------------
def _rembg_remove(img: Image.Image) -> Image.Image:
    from rembg import remove  # 무거운 선택 의존성. 없으면 ImportError → 호출부에서 처리
    out = remove(img)  # PIL 입력 → PIL 반환(버전에 따라 다르면 아래 assert 에서 걸림)
    assert isinstance(out, Image.Image)
    return out.convert("RGBA")


def _has_alpha(img: Image.Image) -> bool:
    if img.mode != "RGBA":
        return False
    lo = img.getchannel("A").getextrema()[0]
    return lo < 255


def prepare(raw_bytes: bytes, remove_bg: str = "auto") -> tuple[Image.Image, list[str]]:
    """열기 → (필요시) 배경 제거 → 콘텐츠(알파) 기준 트림. 트림된 RGBA 반환."""
    warnings: list[str] = []
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")

    has_alpha = _has_alpha(img)
    want_remove = remove_bg == "on" or (remove_bg == "auto" and not has_alpha)
    if want_remove:
        try:
            img = _rembg_remove(img)
            has_alpha = True
        except ImportError:
            if remove_bg == "on":
                warnings.append("rembg 미설치 — 배경을 그대로 둡니다. (requirements-rembg.txt 설치)")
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


# --- 그리드 시트 분리 (여러 이모티콘이 한 장에) -------------------------------
def _bands(mask: list[bool]) -> list[tuple[int, int]]:
    """True 가 연속된 구간 [(start,end), ...] 반환."""
    bands, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            bands.append((start, i)); start = None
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
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
    W, H = img.size
    cells: list[bytes] = []

    def _emit(cell: Image.Image):
        bb = cell.getchannel("A").getbbox()
        if bb:
            cell = cell.crop(bb)
        if cell.width >= min_cell and cell.height >= min_cell:
            b = io.BytesIO(); cell.save(b, format="PNG"); cells.append(b.getvalue())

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
def _checklist(spec: Spec, filenames: list[str], has_main: bool, has_tab: bool) -> str:
    w, h = spec.canvas
    lines = [
        f"[{spec.label}] 제출 체크리스트",
        "=" * 40,
        f"- 필요 개수: {spec.count}장",
        f"- 포함된 이모티콘: {len(filenames)}장",
        f"- 규격: {w}×{h}px, {spec.dpi}dpi, PNG(투명 배경)",
    ]
    if spec.max_bytes:
        lines.append(f"- 장당 용량: {spec.max_bytes // 1024}KB 이하")
    if spec.main:
        lines.append(f"- 대표 이미지 main.png: {spec.main[0]}×{spec.main[1]}px  {'(포함됨)' if has_main else '(미포함 — 대표 슬롯 지정 필요)'}")
    if spec.tab:
        lines.append(f"- 탭 이미지 tab.png: {spec.tab[0]}×{spec.tab[1]}px  {'(포함됨)' if has_tab else '(미포함)'}")
    if len(filenames) < spec.count:
        lines.append(f"\n⚠️ {spec.count - len(filenames)}장 부족합니다. 나머지를 생성해 추가 업로드하세요.")
    lines.append("\n" + spec.notes)
    lines.append("\n※ 출시 전 각 플랫폼 공식 가이드에서 최신 규격을 한 번 더 확인하세요.")
    return "\n".join(lines)


def build_zip(spec: Spec | None, files: dict[str, bytes], main_source: bytes | None = None) -> bytes:
    """files: {파일명: PNG bytes}. spec=None 이면 원본 모드(대표/탭·체크리스트 없이 파일만)."""
    if spec is None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(files):
                z.writestr(name, files[name])
        return buf.getvalue()

    has_main = bool(spec.main and main_source)
    has_tab = bool(spec.tab and main_source)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(name, files[name])
        if main_source and (spec.main or spec.tab):
            src, _ = prepare(main_source, remove_bg="off")  # 이미 투명 규격 PNG → 트림만
            if spec.main:
                data, _ = render(src, spec.main, spec.margin, spec.dpi)
                z.writestr("main.png", data)
            if spec.tab:
                data, _ = render(src, spec.tab, spec.margin, spec.dpi)
                z.writestr("tab.png", data)
        z.writestr("README_제출체크리스트.txt", _checklist(spec, list(files), has_main, has_tab))
    return buf.getvalue()


if __name__ == "__main__":
    # API 없이 파이프라인 자체검증 — 합성 이미지로 규격/알파/dpi/네이밍/용량/외곽선/분리/ZIP 확인
    from PIL import ImageDraw

    from .specs import PLATFORMS, get_spec

    def _blob(size=(500, 400), pos=(60, 40, 300, 280), bg=None) -> bytes:
        im = Image.new("RGBA", size, (bg or (0, 0, 0, 0)))
        ImageDraw.Draw(im).ellipse(list(pos), fill=(230, 120, 90, 255))
        b = io.BytesIO(); im.save(b, format="PNG"); return b.getvalue()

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
    sb = io.BytesIO(); sheet.save(sb, format="PNG"); sheet_bytes = sb.getvalue()
    assert len(split_sheet(sheet_bytes)) == 6, "자동 분리 6컷"
    assert len(split_sheet(sheet_bytes, rows=2, cols=3)) == 6, "균등 분할 6컷"

    # ZIP: OGQ main/tab 파생 + 체크리스트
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
        assert any("체크리스트" in n for n in names)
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
    print("images self-check OK")
