"""플러거블 E2E 스티커 팩 프리뷰 프로바이더.

`generate_prompt_pack()` 이후 단계에 붙는 깔끔한 이미지 생성 경계(`StickerImageProvider`)를 제공한다.
- `StickerPrototypeRenderer` (기본, 제로 API 키): Pillow로 360×320 투명 배경 PNG 스티커 프리뷰
  카드를 즉시 렌더링한다 (캐릭터 DNA 팔레트, 표정별 벡터 마스코트, 감정 배지, 한글 캡션, 흰 스티커 외곽선).
- `GeminiImagenProvider` (선택 훅): `ENABLE_GEMINI_IMAGEN=1` 및 `GOOGLE_API_KEY` 설정 시
  Google Imagen 모델을 호출할 수 있는 확장 포인트.
"""

from __future__ import annotations

import base64
import io
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .specs import Spec, get_spec

DEFAULT_PREVIEW_SIZE = (360, 320)

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")

# 시스템별 한글 지원 폰트 후보 (macOS / Linux / CI 폴백)
_FONT_CANDIDATES = (
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
    "/Library/Fonts/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _parse_hex(value: str | None, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if not value or not isinstance(value, str):
        return fallback
    m = _HEX_RE.match(value.strip())
    if not m:
        return fallback
    h = m.group(1)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _extract_palette(character: dict[str, Any] | None) -> dict[str, tuple[int, int, int]]:
    body = (255, 243, 224)
    cheek = (255, 182, 193)
    accent = (79, 70, 229)
    line = (46, 40, 42)

    if isinstance(character, dict):
        colors = character.get("colors") or []
        if isinstance(colors, list):
            for idx, entry in enumerate(colors):
                if not isinstance(entry, dict):
                    continue
                part = str(entry.get("part") or "").lower()
                rgb = _parse_hex(entry.get("hex"), body)
                if "body" in part or "skin" in part or "fur" in part or idx == 0:
                    body = rgb
                elif "cheek" in part or "blush" in part or "ear" in part:
                    cheek = rgb
                elif idx >= 1:
                    accent = rgb
        line_info = character.get("line")
        if isinstance(line_info, dict) and line_info.get("color"):
            line = _parse_hex(line_info.get("color"), line)

    return {"body": body, "cheek": cheek, "accent": accent, "line": line}


def _detect_mood(expression: str, message: str) -> str:
    txt = f"{expression} {message}".lower()
    if any(k in txt for k in ("사랑", "하트", "행복", "love", "heart")):
        return "love"
    if any(k in txt for k in ("화남", "짜증", "삐짐", "angry", "sulking")):
        return "angry"
    if any(k in txt for k in ("슬픔", "울", "눈물", "sad", "cry")):
        return "sad"
    if any(k in txt for k in ("놀람", "당황", "헐", "대박", "surprised", "shocked")):
        return "surprised"
    if any(k in txt for k in ("졸림", "잘자", "피곤", "월요병", "sleepy", "tired")):
        return "sleepy"
    if any(k in txt for k in ("부끄", "수줍", "shy", "blush")):
        return "shy"
    if any(k in txt for k in ("웃음", "ㅋㅋ", "기쁨", "축하", "불금", "퇴근", "happy", "laugh")):
        return "happy"
    return "cheerful"


_MOOD_BADGE_COLORS: dict[str, tuple[int, int, int]] = {
    "love": (236, 72, 153),
    "angry": (239, 68, 68),
    "sad": (59, 130, 246),
    "surprised": (245, 158, 11),
    "sleepy": (99, 102, 241),
    "shy": (244, 114, 182),
    "happy": (16, 185, 129),
    "cheerful": (24, 24, 27),
}


class StickerImageProvider(ABC):
    """스티커 팩 이미지 생성 프로바이더 추상 인터페이스."""

    name: str = "base"

    @abstractmethod
    def generate_sticker(
        self,
        prompt_item: dict[str, Any],
        character: dict[str, Any],
        spec: Spec,
        *,
        size: tuple[int, int] = DEFAULT_PREVIEW_SIZE,
    ) -> bytes:
        """단일 슬롯에 대한 PNG 바이트 반환."""

    def generate_pack(
        self,
        prompts: list[dict[str, Any]],
        character: dict[str, Any],
        spec: Spec,
        *,
        limit: int = 8,
        size: tuple[int, int] = DEFAULT_PREVIEW_SIZE,
    ) -> list[dict[str, Any]]:
        """슬롯 목록에 대해 최대 limit장의 스티커 프리뷰 생성."""
        clamped = max(1, min(int(limit), 24))
        items: list[dict[str, Any]] = []
        for idx, p in enumerate(prompts[:clamped]):
            png_bytes = self.generate_sticker(p, character, spec, size=size)
            slot_id = p.get("id", idx + 1)
            filename = f"{idx + 1:02d}.png"
            items.append({
                "id": slot_id,
                "slot": idx,
                "expression": str(p.get("expression") or f"슬롯 {idx + 1}"),
                "message": str(p.get("message") or ""),
                "filename": filename,
                "width": size[0],
                "height": size[1],
                "size_bytes": len(png_bytes),
                "preview": "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii"),
                "_bytes": png_bytes,
            })
        return items


class StickerPrototypeRenderer(StickerImageProvider):
    """제로 API 키 로컬 스티커 프로토타입 렌더러 (360×320 투명 RGBA PNG)."""

    name = "prototype"

    def generate_sticker(
        self,
        prompt_item: dict[str, Any],
        character: dict[str, Any],
        spec: Spec,
        *,
        size: tuple[int, int] = DEFAULT_PREVIEW_SIZE,
    ) -> bytes:
        w, h = size
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        palette = _extract_palette(character)
        body_rgb = palette["body"]
        cheek_rgb = palette["cheek"]
        line_rgb = palette["line"]

        expr = str(prompt_item.get("expression") or "표정")
        caption = str(prompt_item.get("message") or "")
        mood = _detect_mood(expr, caption)
        badge_rgb = _MOOD_BADGE_COLORS.get(mood, (24, 24, 27))
        species = str((character or {}).get("species_type") or "character").lower()

        # 1. 투명 캔버스 안쪽 스티커 다이컷 흰색 외곽 배경 (안전 여백 확보)
        pad_x = max(14, int(w * 0.06))
        pad_y = max(12, int(h * 0.06))
        card_box = [pad_x, pad_y, w - pad_x, h - pad_y]
        draw.rounded_rectangle(
            card_box,
            radius=28,
            fill=(255, 255, 255, 245),
            outline=(*line_rgb, 210),
            width=3,
        )

        # 2. 상단 캡션 영역 (있으면 굵은 말풍선 스타일, 없으면 감정 배지 강조)
        caption_font = _load_font(max(18, int(h * 0.088)))
        badge_font = _load_font(max(12, int(h * 0.044)))

        if caption:
            cap_text = caption[:12]
            tb = draw.textbbox((0, 0), cap_text, font=caption_font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            cx = w // 2
            cy = pad_y + 18 + th // 2
            # 흰 테두리 + 진한 글자 (다크/라이트 채팅방 가독성)
            draw.text(
                (cx - tw // 2, cy - th // 2),
                cap_text,
                font=caption_font,
                fill=(*line_rgb, 255),
                stroke_width=3,
                stroke_fill=(255, 255, 255, 255),
            )

        # 3. 중앙 캐릭터 마스코트 실루엣 (캐릭터 DNA 색상 + 종족 귀 디테일)
        cx = w // 2
        cy = int(h * (0.56 if caption else 0.50))
        rx = int(min(w, h) * 0.24)
        ry = int(min(w, h) * 0.21)

        # 종족별 귀/실루엣 변주
        if "rabbit" in species or "토끼" in species:
            ear_w, ear_h = int(rx * 0.34), int(ry * 0.85)
            draw.ellipse([cx - rx // 2 - ear_w // 2, cy - ry - ear_h + 14, cx - rx // 2 + ear_w // 2, cy - ry + 18], fill=(*body_rgb, 255), outline=(*line_rgb, 255), width=4)
            draw.ellipse([cx + rx // 2 - ear_w // 2, cy - ry - ear_h + 14, cx + rx // 2 + ear_w // 2, cy - ry + 18], fill=(*body_rgb, 255), outline=(*line_rgb, 255), width=4)
        elif "bear" in species or "곰" in species or "dog" in species or "강아지" in species:
            er = int(rx * 0.34)
            draw.ellipse([cx - rx + 4, cy - ry - er // 2, cx - rx + 4 + er * 2, cy - ry + er * 3 // 2], fill=(*body_rgb, 255), outline=(*line_rgb, 255), width=4)
            draw.ellipse([cx + rx - 4 - er * 2, cy - ry - er // 2, cx + rx - 4, cy - ry + er * 3 // 2], fill=(*body_rgb, 255), outline=(*line_rgb, 255), width=4)
        else:
            # 고양이/기본 삼각 귀
            left_ear = [(cx - rx + 12, cy - ry + 18), (cx - rx + 4, cy - ry - 26), (cx - rx // 3, cy - ry + 4)]
            right_ear = [(cx + rx - 12, cy - ry + 18), (cx + rx - 4, cy - ry - 26), (cx + rx // 3, cy - ry + 4)]
            draw.polygon(left_ear, fill=(*body_rgb, 255), outline=(*line_rgb, 255))
            draw.polygon(right_ear, fill=(*body_rgb, 255), outline=(*line_rgb, 255))
            draw.line(left_ear + [left_ear[0]], fill=(*line_rgb, 255), width=4)
            draw.line(right_ear + [right_ear[0]], fill=(*line_rgb, 255), width=4)

        # 몸통/얼굴 원형
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(*body_rgb, 255), outline=(*line_rgb, 255), width=4)

        # 볼 터치
        cheek_r = max(7, int(rx * 0.16))
        draw.ellipse([cx - int(rx * 0.62) - cheek_r, cy + 4, cx - int(rx * 0.62) + cheek_r, cy + 4 + cheek_r * 2], fill=(*cheek_rgb, 200))
        draw.ellipse([cx + int(rx * 0.62) - cheek_r, cy + 4, cx + int(rx * 0.62) + cheek_r, cy + 4 + cheek_r * 2], fill=(*cheek_rgb, 200))

        # 표정별 눈·입 드로잉
        eye_dx = int(rx * 0.36)
        eye_y = cy - int(ry * 0.12)
        if mood in ("happy", "love"):
            draw.arc([cx - eye_dx - 10, eye_y - 8, cx - eye_dx + 10, eye_y + 10], 190, 350, fill=(*line_rgb, 255), width=4)
            draw.arc([cx + eye_dx - 10, eye_y - 8, cx + eye_dx + 10, eye_y + 10], 190, 350, fill=(*line_rgb, 255), width=4)
            draw.arc([cx - 14, cy + 2, cx + 14, cy + 22], 10, 170, fill=(*line_rgb, 255), width=4)
            if mood == "love":
                # 작은 하트 포인트
                hx, hy = cx + rx - 6, cy - ry + 6
                draw.ellipse([hx - 9, hy - 6, hx + 1, hy + 4], fill=(236, 72, 153, 255))
                draw.ellipse([hx - 1, hy - 6, hx + 9, hy + 4], fill=(236, 72, 153, 255))
                draw.polygon([(hx - 9, hy + 1), (hx + 9, hy + 1), (hx, hy + 12)], fill=(236, 72, 153, 255))
        elif mood == "angry":
            draw.line([(cx - eye_dx - 10, eye_y - 10), (cx - eye_dx + 10, eye_y - 2)], fill=(*line_rgb, 255), width=4)
            draw.line([(cx + eye_dx + 10, eye_y - 10), (cx + eye_dx - 10, eye_y - 2)], fill=(*line_rgb, 255), width=4)
            draw.ellipse([cx - eye_dx - 5, eye_y, cx - eye_dx + 5, eye_y + 10], fill=(*line_rgb, 255))
            draw.ellipse([cx + eye_dx - 5, eye_y, cx + eye_dx + 5, eye_y + 10], fill=(*line_rgb, 255))
            draw.arc([cx - 12, cy + 12, cx + 12, cy + 28], 190, 350, fill=(*line_rgb, 255), width=4)
        elif mood == "sad":
            draw.ellipse([cx - eye_dx - 6, eye_y - 4, cx - eye_dx + 6, eye_y + 8], fill=(*line_rgb, 255))
            draw.ellipse([cx + eye_dx - 6, eye_y - 4, cx + eye_dx + 6, eye_y + 8], fill=(*line_rgb, 255))
            # 눈물 방울
            draw.ellipse([cx - eye_dx - 4, eye_y + 12, cx - eye_dx + 4, eye_y + 24], fill=(59, 130, 246, 220))
            draw.ellipse([cx + eye_dx - 4, eye_y + 12, cx + eye_dx + 4, eye_y + 24], fill=(59, 130, 246, 220))
            draw.arc([cx - 12, cy + 12, cx + 12, cy + 28], 190, 350, fill=(*line_rgb, 255), width=4)
        elif mood == "surprised":
            draw.ellipse([cx - eye_dx - 8, eye_y - 8, cx - eye_dx + 8, eye_y + 8], fill=(255, 255, 255, 255), outline=(*line_rgb, 255), width=3)
            draw.ellipse([cx + eye_dx - 8, eye_y - 8, cx + eye_dx + 8, eye_y + 8], fill=(255, 255, 255, 255), outline=(*line_rgb, 255), width=3)
            draw.ellipse([cx - eye_dx - 3, eye_y - 3, cx - eye_dx + 3, eye_y + 3], fill=(*line_rgb, 255))
            draw.ellipse([cx + eye_dx - 3, eye_y - 3, cx + eye_dx + 3, eye_y + 3], fill=(*line_rgb, 255))
            draw.ellipse([cx - 8, cy + 8, cx + 8, cy + 26], outline=(*line_rgb, 255), width=4)
        elif mood == "sleepy":
            draw.line([(cx - eye_dx - 10, eye_y + 2), (cx - eye_dx + 10, eye_y + 2)], fill=(*line_rgb, 255), width=4)
            draw.line([(cx + eye_dx - 10, eye_y + 2), (cx + eye_dx + 10, eye_y + 2)], fill=(*line_rgb, 255), width=4)
            draw.ellipse([cx - 6, cy + 10, cx + 6, cy + 20], outline=(*line_rgb, 255), width=3)
            draw.text((cx + rx - 14, cy - ry - 6), "Zzz", font=badge_font, fill=(99, 102, 241, 255))
        else:
            # 기본 밝은 표정 / 부끄러움
            draw.ellipse([cx - eye_dx - 6, eye_y - 6, cx - eye_dx + 6, eye_y + 6], fill=(*line_rgb, 255))
            draw.ellipse([cx + eye_dx - 6, eye_y - 6, cx + eye_dx + 6, eye_y + 6], fill=(*line_rgb, 255))
            draw.ellipse([cx - eye_dx - 2, eye_y - 4, cx - eye_dx + 2, eye_y], fill=(255, 255, 255, 255))
            draw.ellipse([cx + eye_dx - 2, eye_y - 4, cx + eye_dx + 2, eye_y], fill=(255, 255, 255, 255))
            draw.arc([cx - 12, cy + 4, cx + 12, cy + 20], 15, 165, fill=(*line_rgb, 255), width=4)

        # 4. 하단 감정 배지 필 + 슬롯 번호
        slot_num = str(prompt_item.get("id", 1)).zfill(2)
        badge_text = f"#{slot_num} {expr[:12]}"
        bb = draw.textbbox((0, 0), badge_text, font=badge_font)
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        pill_w = min(w - pad_x * 2 - 20, bw + 24)
        pill_h = bh + 12
        px0 = (w - pill_w) // 2
        py0 = h - pad_y - pill_h - 10
        draw.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=pill_h // 2, fill=(*badge_rgb, 235))
        draw.text((px0 + (pill_w - bw) // 2, py0 + (pill_h - bh) // 2 - 1), badge_text, font=badge_font, fill=(255, 255, 255, 255))

        buf = io.BytesIO()
        img.save(buf, format="PNG", dpi=(spec.dpi, spec.dpi), optimize=True)
        return buf.getvalue()


class GeminiImagenProvider(StickerImageProvider):
    """선택적 Gemini Imagen 훅 (`ENABLE_GEMINI_IMAGEN=1` + `GOOGLE_API_KEY` 필요)."""

    name = "gemini_imagen"

    def __init__(self, model: str | None = None) -> None:
        self.model = model or os.getenv("GEMINI_IMAGEN_MODEL", "imagen-3.0-generate-002")

    @staticmethod
    def is_enabled() -> bool:
        return os.getenv("ENABLE_GEMINI_IMAGEN", "").strip().lower() in ("1", "true", "yes") and bool(
            os.getenv("GOOGLE_API_KEY")
        )

    def generate_sticker(
        self,
        prompt_item: dict[str, Any],
        character: dict[str, Any],
        spec: Spec,
        *,
        size: tuple[int, int] = DEFAULT_PREVIEW_SIZE,
    ) -> bytes:
        if not self.is_enabled():
            raise RuntimeError(
                "Gemini Imagen 프로바이더가 비활성화되어 있습니다. "
                "ENABLE_GEMINI_IMAGEN=1 및 GOOGLE_API_KEY 환경변수를 설정하세요."
            )
        from google import genai

        client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))
        prompt_text = str(prompt_item.get("prompt_text") or prompt_item.get("expression") or "")
        result = client.models.generate_images(
            model=self.model,
            prompt=prompt_text,
            config={"number_of_images": 1},
        )
        generated = getattr(result, "generated_images", None) or []
        if not generated:
            raise RuntimeError("Imagen 응답에 생성된 이미지가 없습니다.")
        raw_bytes = generated[0].image.image_bytes
        with Image.open(io.BytesIO(raw_bytes)) as im:
            rgba = im.convert("RGBA")
            rgba.thumbnail(size, Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", size, (0, 0, 0, 0))
            ox = (size[0] - rgba.width) // 2
            oy = (size[1] - rgba.height) // 2
            canvas.paste(rgba, (ox, oy), rgba)
            buf = io.BytesIO()
            canvas.save(buf, format="PNG", dpi=(spec.dpi, spec.dpi), optimize=True)
            return buf.getvalue()


def get_image_provider(provider_name: str | None = None) -> StickerImageProvider:
    """요청된 프로바이더 또는 환경변수(STICKER_IMAGE_PROVIDER) 기준 인스턴스 반환."""
    name = (provider_name or os.getenv("STICKER_IMAGE_PROVIDER") or "prototype").strip().lower()
    if name == "prototype":
        return StickerPrototypeRenderer()
    if name == "gemini_imagen":
        return GeminiImagenProvider()
    raise ValueError(f"알 수 없는 스티커 이미지 프로바이더: {name!r} (가능: prototype, gemini_imagen)")


def generate_pack_preview(
    prompts: list[dict[str, Any]],
    character: dict[str, Any],
    platform: str | Spec = "kakao_static",
    *,
    limit: int = 8,
    provider_name: str | None = None,
    size: tuple[int, int] = DEFAULT_PREVIEW_SIZE,
) -> dict[str, Any]:
    """프롬프트 팩을 받아 1클릭 E2E 스티커 프리뷰 PNG 세트(base64)를 생성."""
    spec = platform if isinstance(platform, Spec) else get_spec(platform)
    provider = get_image_provider(provider_name)
    raw_items = provider.generate_pack(prompts, character or {}, spec, limit=limit, size=size)

    public_items = []
    file_map: dict[str, bytes] = {}
    for item in raw_items:
        png_bytes = item.pop("_bytes")
        file_map[item["filename"]] = png_bytes
        public_items.append(item)

    return {
        "provider": provider.name,
        "platform": spec.key,
        "platform_label": spec.label,
        "width": size[0],
        "height": size[1],
        "count": len(public_items),
        "total_slots": len(prompts),
        "items": public_items,
        "_files": file_map,
    }
