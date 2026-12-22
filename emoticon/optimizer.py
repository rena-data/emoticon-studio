"""플랫폼 납품 규격 원클릭 자동 보정기 (Delivery Spec Auto-Optimizer).

모든 규격 기준(캔버스 크기·대표/탭 크기·DPI·용량 상한)은 emoticon/specs.py 의
단일 소스 오브 트루스(PLATFORMS / get_spec)에서만 읽는다.

파이프라인:
1. open_image()로 디컴프레션 폭탄 차단 및 EXIF 방향 보정
2. (옵션) remove_bg=True 시 가장자리 연결 단색 배경 투명화(_edge_bg_remove)
3. 알파 기준 트림 → padding_ratio 여백을 둔 LANCZOS 비율 유지 리사이즈 → 투명 RGBA 캔버스 중앙 배치
4. max_bytes 초과 시 포맷별 스마트 압축:
   - PNG: optimize=True → 실패 시 알파 보존 FASTOCTREE 팔레트 양자화(256 → 128 → 64색)
   - WebP: 품질 이진 탐색(90 → 40)으로 용량 상한 내 최고 화질 선택
"""

import io

from PIL import Image

from .images import _edge_bg_remove, _has_alpha, open_image
from .specs import Spec, get_spec

_VALID_KINDS = ("main", "sticker", "canvas", "cover", "representative", "tab")
_VALID_FORMATS = ("PNG", "WEBP")
_PNG_QUANTIZE_STEPS = (256, 128, 64)
_WEBP_MIN_QUALITY = 40
_WEBP_MAX_QUALITY = 90


def _resolve_target_size(spec: Spec, kind: str) -> tuple[int, int]:
    """kind 에 해당하는 목표 (width, height)를 spec 에서 조회한다."""
    if kind in ("main", "sticker", "canvas"):
        return spec.canvas
    if kind in ("cover", "representative"):
        return spec.main or spec.canvas
    if kind == "tab":
        return spec.tab or spec.canvas
    raise ValueError(f"알 수 없는 kind: {kind!r} (가능: {', '.join(_VALID_KINDS)})")


def _encode_png(img: Image.Image, dpi: int, optimize: bool = True) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(dpi, dpi), optimize=optimize)
    return buf.getvalue()


def _encode_webp(img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality, method=6)
    return buf.getvalue()


def _compress_png(
    canvas: Image.Image,
    dpi: int,
    max_bytes: int | None,
    actions: list[str],
) -> tuple[bytes, bool]:
    """PNG 저장 및 용량 상한 초과 시 알파 보존 팔레트 양자화(256→128→64)."""
    best = _encode_png(canvas, dpi=dpi, optimize=True)
    actions.append("png_optimized")
    if max_bytes is None or len(best) <= max_bytes:
        return best, True

    for colors in _PNG_QUANTIZE_STEPS:
        quantized = canvas.quantize(
            colors=colors,
            method=Image.Quantize.FASTOCTREE,
            dither=Image.Dither.FLOYDSTEINBERG,
        )
        candidate = _encode_png(quantized, dpi=dpi, optimize=True)
        if len(candidate) < len(best):
            best = candidate
        if len(candidate) <= max_bytes:
            actions.append(f"png_quantized:{colors}")
            return candidate, True

    actions.append(f"png_quantized:{_PNG_QUANTIZE_STEPS[-1]}_over_limit")
    return best, len(best) <= max_bytes


def _compress_webp(
    canvas: Image.Image,
    max_bytes: int | None,
    actions: list[str],
) -> tuple[bytes, bool]:
    """WebP 저장 및 용량 상한 초과 시 품질 이진 탐색(90→40)."""
    high_bytes = _encode_webp(canvas, quality=_WEBP_MAX_QUALITY)
    if max_bytes is None or len(high_bytes) <= max_bytes:
        actions.append(f"webp_quality:{_WEBP_MAX_QUALITY}")
        return high_bytes, True

    lo, hi = _WEBP_MIN_QUALITY, _WEBP_MAX_QUALITY - 1
    best_valid: tuple[int, bytes] | None = None
    lowest_bytes: bytes | None = None

    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = _encode_webp(canvas, quality=mid)
        if mid == _WEBP_MIN_QUALITY:
            lowest_bytes = candidate
        if len(candidate) <= max_bytes:
            best_valid = (mid, candidate)
            lo = mid + 1
        else:
            hi = mid - 1

    if best_valid is not None:
        q, data = best_valid
        actions.append(f"webp_quality:{q}")
        return data, True

    fallback = lowest_bytes if lowest_bytes is not None else _encode_webp(canvas, quality=_WEBP_MIN_QUALITY)
    actions.append(f"webp_quality:{_WEBP_MIN_QUALITY}_over_limit")
    return fallback, len(fallback) <= max_bytes


def optimize_for_platform(
    image_bytes: bytes,
    platform: str,
    kind: str = "main",
    remove_bg: bool = False,
    padding_ratio: float = 0.06,
    output_format: str | None = None,
) -> dict:
    """단일 이미지를 플랫폼 납품 규격에 맞게 자동 보정한다.

    Args:
        image_bytes: 원본 이미지 바이트 (PNG/JPEG/WebP 등).
        platform: emoticon/specs.py 에 등록된 플랫폼 키.
        kind: "main" | "sticker" | "canvas" | "cover" | "representative" | "tab".
        remove_bg: True 이면 가장자리 연결 배경을 투명 처리한다.
        padding_ratio: 캔버스 각 변에 확보할 여백 비율 (0.0 <= padding_ratio < 0.45).
        output_format: 출력 포맷("PNG" 또는 "WEBP"). None 이면 "PNG".

    Returns:
        {
            "bytes": bytes,
            "format": str,
            "width": int,
            "height": int,
            "size_bytes": int,
            "size_kb": float,
            "max_kb": float | None,
            "within_limit": bool,
            "platform": str,
            "kind": str,
            "actions": list[str],
        }
    """
    spec = get_spec(platform)
    target_w, target_h = _resolve_target_size(spec, kind)

    if not (0.0 <= padding_ratio < 0.45):
        raise ValueError("padding_ratio 는 0.0 이상 0.45 미만이어야 합니다.")

    fmt = (output_format or "PNG").upper()
    if fmt not in _VALID_FORMATS:
        raise ValueError(f"지원하지 않는 출력 포맷입니다: {fmt!r} (가능: {', '.join(_VALID_FORMATS)})")

    img = open_image(image_bytes)
    orig_w, orig_h = img.size
    orig_mode = img.mode
    actions: list[str] = []

    if orig_mode != "RGBA":
        img = img.convert("RGBA")
        actions.append(f"converted_rgba:{orig_mode}")

    if remove_bg:
        img = _edge_bg_remove(img)
        actions.append("edge_bg_removed")

    # 콘텐츠 바운딩 박스 트림 (알파가 있는 경우 투명 여백 제거 후 균일 여백 재적용)
    bbox = img.getchannel("A").getbbox() if _has_alpha(img) else img.getbbox()
    if bbox:
        if bbox != (0, 0, img.width, img.height):
            img = img.crop(bbox)
            actions.append("trimmed_bounds")
    else:
        actions.append("empty_alpha_canvas")

    # padding_ratio 여백을 확보한 비율 유지 LANCZOS 리사이즈 + 투명 RGBA 캔버스 중앙 배치
    usable_w = max(1, round(target_w * (1.0 - 2.0 * padding_ratio)))
    usable_h = max(1, round(target_h * (1.0 - 2.0 * padding_ratio)))
    scale = min(usable_w / img.width, usable_h / img.height)
    nw = max(1, min(target_w, round(img.width * scale)))
    nh = max(1, min(target_h, round(img.height * scale)))

    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    ox = (target_w - nw) // 2
    oy = (target_h - nh) // 2
    canvas.paste(resized, (ox, oy), resized)

    if (orig_w, orig_h) != (target_w, target_h):
        actions.append(f"resized:{orig_w}x{orig_h}->{target_w}x{target_h}")
    if padding_ratio > 0:
        actions.append(f"padded:{round(padding_ratio * 100, 1)}%")

    if fmt == "WEBP":
        out_bytes, within_limit = _compress_webp(canvas, spec.max_bytes, actions)
    else:
        out_bytes, within_limit = _compress_png(canvas, spec.dpi, spec.max_bytes, actions)

    size_bytes = len(out_bytes)
    return {
        "bytes": out_bytes,
        "format": fmt,
        "width": target_w,
        "height": target_h,
        "size_bytes": size_bytes,
        "size_kb": round(size_bytes / 1024, 2),
        "max_kb": round(spec.max_bytes / 1024, 2) if spec.max_bytes is not None else None,
        "within_limit": within_limit,
        "platform": spec.key,
        "kind": kind,
        "actions": actions,
    }
