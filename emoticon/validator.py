"""플랫폼 규격 자동 검수(Compliance Validator) — specs.Spec 기준 Pass/Fail/Warn 체크리스트.

모든 규격 기준은 emoticon/specs.py 의 Spec 에서 읽으며 숫자를 하드코딩하지 않는다.
검증 항목:
1. format: PNG 포맷 여부
2. dimensions: 캔버스 픽셀 크기 일치 여부
3. file_size: max_bytes 이하 여부 (제한 없는 플랫폼은 pass)
4. transparency: RGBA 알파 채널 및 실제 투명 배경 존재 여부 + 빈 이미지 여부
5. dpi: 72dpi 이상 여부 (메타데이터 미포함 시 warn)
6. safety_margin: 콘텐츠 바운딩 박스가 spec.margin 안전 여백 안에 들어오는지 여부
"""

import io
import math

from PIL import Image, ImageOps, UnidentifiedImageError

from .images import MAX_IMAGE_PIXELS, InvalidImageError
from .specs import Spec


def _check(check_id: str, label: str, status: str, actual: str, expected: str, message: str) -> dict:
    return {
        "id": check_id,
        "label": label,
        "status": status,  # "pass" | "fail" | "warn"
        "actual": actual,
        "expected": expected,
        "message": message,
    }


def validate_image(raw_bytes: bytes, spec: Spec, filename: str = "") -> dict:
    """단일 이미지 바이트를 spec 규격에 대조해 Pass/Fail/Warn 체크리스트 반환."""
    if not raw_bytes:
        raise InvalidImageError("빈 이미지 파일입니다.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            w, h = opened.size
            if w <= 0 or h <= 0 or (w * h) > MAX_IMAGE_PIXELS:
                raise InvalidImageError(
                    f"이미지 해상도가 허용 범위(최대 {MAX_IMAGE_PIXELS:,}px)를 초과합니다."
                )
            fmt = (opened.format or "").upper()
            orig_mode = opened.mode
            raw_dpi = opened.info.get("dpi")
            opened.load()
            img = ImageOps.exif_transpose(opened).copy()
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as e:
        raise InvalidImageError("손상되었거나 올바르지 않은 이미지 파일입니다.") from e

    w, h = img.size
    exp_w, exp_h = spec.canvas
    size_bytes = len(raw_bytes)
    size_kb = round(size_bytes / 1024, 1)

    checks: list[dict] = []

    # 1. PNG 포맷
    if fmt == "PNG":
        checks.append(_check("format", "파일 형식", "pass", fmt, "PNG", "PNG 형식입니다."))
    else:
        checks.append(_check(
            "format", "파일 형식", "fail", fmt or "UNKNOWN", "PNG",
            f"PNG 형식이 필요합니다 (현재: {fmt or '알 수 없음'}).",
        ))

    # 2. 캔버스 크기
    if (w, h) == (exp_w, exp_h):
        checks.append(_check(
            "dimensions", "캔버스 크기", "pass", f"{w}×{h}px", f"{exp_w}×{exp_h}px",
            "플랫폼 규격 크기와 정확히 일치합니다.",
        ))
    else:
        checks.append(_check(
            "dimensions", "캔버스 크기", "fail", f"{w}×{h}px", f"{exp_w}×{exp_h}px",
            f"규격 크기({exp_w}×{exp_h}px)와 다릅니다 (현재: {w}×{h}px).",
        ))

    # 3. 파일 용량
    if spec.max_bytes is None:
        checks.append(_check(
            "file_size", "파일 용량", "pass", f"{size_kb}KB", "제한 없음",
            "용량 상한이 없는 플랫폼입니다.",
        ))
    else:
        limit_kb = spec.max_bytes // 1024
        if size_bytes <= spec.max_bytes:
            checks.append(_check(
                "file_size", "파일 용량", "pass", f"{size_kb}KB", f"≤{limit_kb}KB",
                f"용량 제한({limit_kb}KB) 이내입니다.",
            ))
        else:
            checks.append(_check(
                "file_size", "파일 용량", "fail", f"{size_kb}KB", f"≤{limit_kb}KB",
                f"파일 크기({size_kb}KB)가 제한({limit_kb}KB)을 초과했습니다.",
            ))

    # 4. 투명 배경 (알파 채널 또는 팔레트 tRNS 투명 데이터 + 실제 투명 픽셀 + 비어있지 않음)
    rgba = img.convert("RGBA")
    has_alpha_band = "A" in img.getbands() or bool(getattr(img, "has_transparency_data", False))
    alpha_min, alpha_max = (rgba.getchannel("A").getextrema() if has_alpha_band else (255, 255))
    if not has_alpha_band:
        checks.append(_check(
            "transparency", "투명 배경", "fail", orig_mode, "RGBA (투명 배경)",
            f"알파 채널이 없습니다 (현재 모드: {orig_mode}).",
        ))
    elif alpha_max == 0:
        checks.append(_check(
            "transparency", "투명 배경", "fail", "완전 투명(빈 이미지)", "RGBA (콘텐츠 포함)",
            "이미지가 완전히 투명하여 보이는 콘텐츠가 없습니다.",
        ))
    elif alpha_min == 255:
        checks.append(_check(
            "transparency", "투명 배경", "fail", "불투명(투명 픽셀 없음)", "RGBA (투명 배경)",
            "RGBA 모드이지만 투명한 배경 픽셀이 없습니다.",
        ))
    else:
        checks.append(_check(
            "transparency", "투명 배경", "pass", f"{orig_mode} (alpha {alpha_min}~{alpha_max})", "RGBA (투명 배경)",
            "투명 배경이 정상적으로 포함되어 있습니다.",
        ))

    # 5. DPI 메타데이터
    dpi_val = round(raw_dpi[0]) if (isinstance(raw_dpi, tuple) and raw_dpi and raw_dpi[0]) else None
    if dpi_val is None:
        checks.append(_check(
            "dpi", "해상도(DPI)", "warn", "미지정", f"≥{spec.dpi}dpi",
            f"PNG DPI 메타데이터가 없습니다 (권장: {spec.dpi}dpi 이상).",
        ))
    elif dpi_val >= spec.dpi:
        checks.append(_check(
            "dpi", "해상도(DPI)", "pass", f"{dpi_val}dpi", f"≥{spec.dpi}dpi",
            f"해상도 기준({spec.dpi}dpi 이상)을 충족합니다.",
        ))
    else:
        checks.append(_check(
            "dpi", "해상도(DPI)", "fail", f"{dpi_val}dpi", f"≥{spec.dpi}dpi",
            f"DPI({dpi_val})가 최소 기준({spec.dpi}dpi)보다 낮습니다.",
        ))

    # 6. 안전 여백 (콘텐츠 바운딩 박스가 spec.margin 이내인지 확인)
    bbox = rgba.getchannel("A").getbbox() if has_alpha_band else rgba.getbbox()
    if not bbox:
        checks.append(_check(
            "safety_margin", "안전 여백", "fail", "콘텐츠 없음", f"캔버스 대비 ≤{int(spec.margin * 100)}%",
            "콘텐츠 영역을 찾을 수 없습니다.",
        ))
    else:
        bw = bbox[2] - bbox[0]
        bh = bbox[3] - bbox[1]
        ratio = max(bw / w, bh / h) if w > 0 and h > 0 else 1.0
        # 1px 반올림 오차 허용
        max_w = math.ceil(w * spec.margin) + 1
        max_h = math.ceil(h * spec.margin) + 1
        touches_edge = bbox[0] == 0 or bbox[1] == 0 or bbox[2] == w or bbox[3] == h
        if bw <= max_w and bh <= max_h and not touches_edge:
            checks.append(_check(
                "safety_margin", "안전 여백", "pass", f"{round(ratio * 100, 1)}% ({bw}×{bh}px)",
                f"≤{int(spec.margin * 100)}%",
                "사방 안전 여백이 적절히 확보되어 있습니다.",
            ))
        else:
            checks.append(_check(
                "safety_margin", "안전 여백", "warn", f"{round(ratio * 100, 1)}% ({bw}×{bh}px)",
                f"≤{int(spec.margin * 100)}%",
                "콘텐츠가 가장자리에 너무 가깝거나 안전 여백을 초과합니다.",
            ))

    failed = sum(1 for c in checks if c["status"] == "fail")
    warnings = sum(1 for c in checks if c["status"] == "warn")
    passed_count = sum(1 for c in checks if c["status"] == "pass")

    return {
        "filename": filename,
        "platform": spec.key,
        "passed": failed == 0,
        "summary": {
            "total": len(checks),
            "passed": passed_count,
            "failed": failed,
            "warnings": warnings,
        },
        "meta": {
            "width": w,
            "height": h,
            "size_bytes": size_bytes,
            "size_kb": size_kb,
            "format": fmt or "UNKNOWN",
            "mode": orig_mode,
            "dpi": dpi_val,
        },
        "checks": checks,
    }


def validate_pack(files: list[tuple[str, bytes]], spec: Spec) -> dict:
    """여러 이미지 묶음을 플랫폼 규격(개수 포함)에 대조해 종합 검수 리포트 반환."""
    items = [validate_image(raw, spec, filename=name) for name, raw in files]
    actual_count = len(items)
    count_ok = actual_count == spec.count
    count_check = _check(
        "pack_count",
        "세트 개수",
        "pass" if count_ok else "warn",
        f"{actual_count}장",
        f"{spec.count}장",
        "플랫폼 권장 세트 개수와 일치합니다." if count_ok
        else f"권장 개수({spec.count}장)와 다릅니다 (현재 {actual_count}장).",
    )
    all_images_passed = bool(items) and all(item["passed"] for item in items)
    return {
        "platform": spec.key,
        "label": spec.label,
        "passed": all_images_passed,
        "count_check": count_check,
        "summary": {
            "total_files": actual_count,
            "passed_files": sum(1 for item in items if item["passed"]),
            "failed_files": sum(1 for item in items if not item["passed"]),
            "expected_count": spec.count,
        },
        "items": items,
    }
