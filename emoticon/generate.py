"""스케치 분석 → 캐릭터 DNA(JSON) → N개 이미지 프롬프트.

v1 생성 모드는 "prompt_export": 서버는 프롬프트까지만 만들고, 실제 픽셀 생성은
사용자가 무료 ChatGPT/Gemini 웹에서 한다. 픽셀 생성 단계는 generate_prompt_pack()
하나가 유일한 경계(seam)이며, 향후 자동생성 프로바이더는 여기 딕셔너리에 한 줄 추가.
"""

import json
import os
import random
import re

from google.genai import types

from .gemini_client import call_json, image_to_part
from .specs import Spec, spec_sheet


# --- 표정/메시지 택소노미 (누적: 24 → 32 → 42) --------------------------------
# label = UI 표시용 한국어, expr/action = 이미지 모델용 영어 묘사, text = 한글 캡션("" 이면 글자 없음)
TAXONOMY: list[dict] = [
    # 감정 12
    {"label": "기쁨", "expr": "big bright happy smile, sparkling eyes, cheerful", "action": "", "text": ""},
    {"label": "행복", "expr": "blissful gentle smile, rosy blushing cheeks", "action": "", "text": ""},
    {"label": "슬픔", "expr": "teary glossy eyes, downturned mouth, sad", "action": "", "text": ""},
    {"label": "펑펑 울음", "expr": "crying loudly, streams of tears, wide open mouth", "action": "", "text": ""},
    {"label": "화남", "expr": "angry, puffed cheeks, furrowed brows, small steam puff", "action": "arms crossed", "text": ""},
    {"label": "삐짐", "expr": "sulking, pouting, cheeks puffed", "action": "turned halfway away", "text": ""},
    {"label": "사랑", "expr": "in love, happy, small floating hearts around", "action": "blowing a heart", "text": ""},
    {"label": "놀람", "expr": "surprised, very wide eyes, open mouth, shocked", "action": "", "text": ""},
    {"label": "졸림", "expr": "sleepy, drooping half-closed eyes, nodding off", "action": "small 'Zzz' bubble", "text": ""},
    {"label": "피곤", "expr": "exhausted, tired half-lidded eyes, drained", "action": "shoulders slumped", "text": ""},
    {"label": "웃음 폭발", "expr": "laughing hard, eyes squeezed shut, tears of joy", "action": "holding belly", "text": "ㅋㅋㅋ"},
    {"label": "부끄러움", "expr": "shy, blushing strongly", "action": "both hands on cheeks", "text": ""},
    # 메시지/액션 12
    {"label": "OK", "expr": "confident cheerful face", "action": "making an OK sign with hand", "text": "OK"},
    {"label": "굿", "expr": "confident happy face", "action": "big thumbs up", "text": "굿!"},
    {"label": "감사", "expr": "grateful warm face", "action": "polite deep bow", "text": "감사합니다"},
    {"label": "축하", "expr": "celebrating excited face", "action": "party popper and confetti", "text": "축하해"},
    {"label": "파이팅", "expr": "determined energetic face", "action": "one fist raised up", "text": "파이팅"},
    {"label": "미안", "expr": "sorry apologetic face", "action": "hands pressed together pleading", "text": "미안해"},
    {"label": "사랑해", "expr": "loving happy face", "action": "making a big heart with both arms", "text": "사랑해"},
    {"label": "응원", "expr": "cheering bright face", "action": "waving a small flag or cheer stick", "text": "화이팅"},
    {"label": "안녕", "expr": "friendly smiling face", "action": "waving one hand in greeting", "text": "안녕!"},
    {"label": "잘자", "expr": "cozy sleepy content face", "action": "tucked under a blanket, small moon", "text": "잘자"},
    {"label": "밥먹자", "expr": "hungry happy face", "action": "holding a spoon", "text": "밥 먹자"},
    {"label": "콜", "expr": "playful confident face", "action": "winking with a thumbs up", "text": "콜!"},
    # +8 → 32 (카톡 정지)
    {"label": "뿌듯", "expr": "proud satisfied face, sparkling", "action": "chest puffed out", "text": ""},
    {"label": "심심", "expr": "bored blank face, looking away", "action": "chin resting on hand", "text": ""},
    {"label": "당황", "expr": "flustered panicking face, cold sweat drop", "action": "", "text": ""},
    {"label": "걱정", "expr": "worried uneasy face", "action": "fidgeting, hands together", "text": ""},
    {"label": "대박", "expr": "amazed astonished face, eyes popping", "action": "", "text": "대박"},
    {"label": "헐", "expr": "stunned dumbfounded face, frozen", "action": "", "text": "헐"},
    {"label": "출근", "expr": "reluctant tired face, morning", "action": "trudging with a shoulder bag", "text": "출근"},
    {"label": "퇴근", "expr": "overjoyed relieved face", "action": "running happily", "text": "퇴근!"},
    # +10 → 42 (미니)
    {"label": "수고했어", "expr": "warm caring face", "action": "patting gesture, comforting", "text": "수고했어"},
    {"label": "보고싶어", "expr": "longing wistful face", "action": "looking out a window", "text": "보고싶어"},
    {"label": "어디야", "expr": "curious searching face", "action": "looking around", "text": "어디야?"},
    {"label": "기다려", "expr": "impatient waiting face", "action": "small ticking clock nearby", "text": "기다려"},
    {"label": "알겠어", "expr": "attentive obedient face", "action": "saluting", "text": "알겠어"},
    {"label": "노노", "expr": "refusing firm face", "action": "arms crossed in an X", "text": "NO"},
    {"label": "최고", "expr": "triumphant proud face, sparkling", "action": "wearing a small crown", "text": "최고!"},
    {"label": "부탁해", "expr": "pleading hopeful face", "action": "both hands together begging", "text": "부탁해"},
    {"label": "불금", "expr": "excited party-mood face", "action": "arms up celebrating", "text": "불금!"},
    {"label": "월요병", "expr": "drained zombie-like monday-blues face, dark aura", "action": "", "text": "월요병"},
]
assert len(TAXONOMY) >= 42, "택소노미는 최소 42종이어야 한다"


# --- 캐릭터 분석 (Gemini 비전, 무료 티어) -------------------------------------
ANALYSIS_SYSTEM_PROMPT = """너는 이모티콘 캐릭터 분석가다. 업로드된 스케치/그림 한 장을 보고,
이후 여러 장의 이모티콘에서 '똑같은 캐릭터'를 재현할 수 있도록 최소한의 재현 가능한
'캐릭터 DNA'를 추출한다. 색은 반드시 실제 이미지에서 샘플링해 hex로 고정하라
(일관성이 정밀도보다 중요 — 확실치 않아도 하나의 값으로 확정하라).
distinctive_features 는 이 캐릭터를 '이 캐릭터'로 알아보게 하는 특징만 담아라.
반드시 아래 JSON 스키마만 출력한다(설명·마크다운 금지)."""

ANALYSIS_PROMPT = """이 그림 속 주인공 캐릭터를 분석해 아래 JSON으로만 답하라.

{
  "name": "짧은 캐릭터 이름(추정 가능, 한국어)",
  "species_type": "예: cat / dog / bear / rabbit / human girl / blob creature / bread",
  "one_line_identity": "프롬프트 맨 위에 박을 영어 1문장 정체성",
  "colors": [
    {"part": "body", "hex": "#RRGGBB", "name": "cream white"},
    {"part": "cheeks", "hex": "#RRGGBB", "name": "pink blush"}
  ],
  "distinctive_features": ["이 캐릭터의 핵심 특징 3~6개(영어)"],
  "accessories": ["항상 착용하는 것만(없으면 빈 배열)"],
  "art_style": "예: flat 2D cartoon sticker, kawaii chibi, thick-outline cel style",
  "line": {"weight": "bold uniform / thin / none", "color": "#RRGGBB"},
  "shape_language": "예: rounded and soft, no sharp corners",
  "shading": "예: flat no shading / minimal cel-shading",
  "consistency_anchors": ["모든 이미지에서 100% 유지할 항목만 압축(영어)"],
  "negative": ["매 프롬프트 끝에 붙일 금지 목록(영어)"]
}

캐릭터를 전혀 찾을 수 없으면 {"no_character": true, "reason": "이유(한국어)"} 만 출력하라."""


def _validate_character(result: dict) -> None:
    if result.get("no_character"):
        raise ValueError(result.get("reason", "그림에서 캐릭터를 인식하지 못했습니다."))
    if not result.get("species_type"):
        raise ValueError("캐릭터 분석 결과에 species_type 이 없습니다.")
    if not isinstance(result.get("colors"), list) or not result["colors"]:
        raise ValueError("캐릭터 분석 결과에 colors 가 없습니다.")


def _prep_for_vision(image):
    """비전 전송용 전처리: RGB 변환(RGBA/P 스케치의 JPEG 저장 크래시 방지) + 다운스케일."""
    image = image.convert("RGB")
    image.thumbnail((1024, 1024))  # 큰 스케치 축소 — 토큰/시간 절약, 무료 티어 배려
    return image


def analyze_sketch(image) -> dict:
    """스케치 이미지(PIL) → 캐릭터 DNA dict. 모델 폴백 + 키 이중화(gemini_client)."""
    img_part = image_to_part(_prep_for_vision(image))
    config = types.GenerateContentConfig(
        system_instruction=ANALYSIS_SYSTEM_PROMPT,
        response_mime_type="application/json",
        temperature=0.2,
    )
    return call_json([ANALYSIS_PROMPT, img_part], config, validate=_validate_character)


# --- 프롬프트 빌더 ------------------------------------------------------------
def _fmt_colors(character: dict) -> str:
    parts = []
    for c in character.get("colors", []) or []:
        hexv = c.get("hex", "")
        name = c.get("name", "")
        part = c.get("part", "")
        parts.append(f"{part} {hexv} ({name})".strip())
    return "; ".join(p for p in parts if p) or "keep the original sketch colors exactly"


def _join(items, fallback=""):
    items = [str(x) for x in (items or []) if str(x).strip()]
    return ", ".join(items) or fallback


# --- 화풍(아트 스타일) 프리셋 -------------------------------------------------
# "" = 원본 유지(스케치에서 분석된 화풍). 그 외는 프롬프트의 화풍 구절을 통째로 대체.
STYLE_LABELS = {
    "": "원본 유지", "cute": "귀여운 카툰", "bold": "두꺼운 외곽선(카톡풍)",
    "minimal": "미니멀 라인", "flat": "심플 플랫", "3d": "3D 입체",
    "pixel": "픽셀아트", "watercolor": "수채화", "anime": "애니풍", "crayon": "크레용 손그림",
}
ART_STYLES = {
    "cute": "cute kawaii chibi cartoon sticker, soft rounded shapes, clean bold outline, flat bright colors",
    "bold": "flat 2D sticker with thick bold uniform dark outline, high-contrast flat colors, KakaoTalk emoticon style",
    "minimal": "minimal simple line-art sticker, thin clean single-weight outline, flat minimal colors, lots of empty space",
    "flat": "flat vector illustration, little or no outline, solid flat colors, clean geometric simple shapes",
    "3d": "cute 3D-rendered character, soft studio lighting, smooth glossy rounded surfaces, subtle soft shadows",
    "pixel": "retro pixel-art sprite, crisp blocky pixels, small limited color palette, no anti-aliasing",
    "watercolor": "soft watercolor illustration, gentle color washes and gradients, light sketchy outline, textured paper feel",
    "anime": "soft anime / Ghibli-inspired illustration, gentle cel shading, delicate clean linework, warm soft colors",
    "crayon": "hand-drawn crayon doodle style, rough textured childlike strokes, warm playful charm",
    "retro": "1930s rubber-hose retro cartoon, bold black ink outlines, vintage aged paper texture",
    "oil": "textured oil painting, thick visible brush strokes, rich painterly colors",
    "pencil": "detailed graphite pencil sketch, soft hand-drawn shading, monochrome",
    "enamel": "hard enamel pin badge, glossy solid filled colors, metallic outline, clean flat",
    "gothic_clay": "dark gothic sculpted clay and cracked stone texture, dramatic candlelit shadows, muted monochrome",
    "cyborg": "half-human half-robot cyborg, exposed metallic circuitry, glowing cybernetic eye, sci-fi",
    "surreal": "surrealist dreamlike scene, melting forms and symbolic elements, Dali-inspired",
}

def build_image_prompt(subject: str, style: str = "", details: str = "") -> str:
    """주제 + 예술 화풍 → 무료 웹에 붙여넣을 단일 이미지 프롬프트."""
    subject = (subject or "").strip()
    parts = [f"Create a single high-quality image of: {subject}." if subject
             else "Create a single high-quality illustration."]
    if style in ART_STYLES:
        parts.append(f"Art style: {ART_STYLES[style]}.")
    details = (details or "").strip()
    if details:
        parts.append(f"Additional details: {details}.")
    parts.append("Clean balanced composition, high detail, no watermark, no text unless requested.")
    return "\n".join(parts)


def _art_line(character: dict, style: str = "") -> str:
    """화풍 구절. style 프리셋이 있으면 통째로 대체, 없으면 캐릭터 분석값 사용."""
    preset = ART_STYLES.get(style, "") if style else ""
    if preset:
        return f"- Art style: {preset}."
    line = character.get("line", {}) or {}
    return (f"- Art style: {character.get('art_style', 'flat 2D cartoon sticker')}, "
            f"{line.get('weight', 'bold')} outline in {line.get('color', '#3a2e2e')}, "
            f"{character.get('shading', 'flat, no shading')}, {character.get('shape_language', 'rounded soft shapes')}.")


def build_one_prompt(character: dict, item: dict, spec: Spec, style: str = "", props=None) -> str:
    """캐릭터 DNA + 표정/메시지 1개 + 플랫폼 → 무료 웹에 붙여넣을 영어 이미지 프롬프트."""
    w, h = spec.canvas
    if w == h:
        comp = "Square 1:1 composition"
    else:
        comp = f"{w}×{h} {'portrait' if h > w else 'landscape'} composition (do not force it into a square)"
    caption = item.get("text", "")
    action = item.get("action", "")

    parts = [
        f"A single {character.get('species_type', 'character')} character sticker — "
        f"{character.get('one_line_identity', 'a cute mascot character')}.",
        "",
        "CHARACTER (keep 100% identical in every image):",
        _art_line(character, style),
        f"- Exact colors: {_fmt_colors(character)}.",
        f"- Signature features (must appear): {_join(character.get('distinctive_features'), 'as in the reference')}.",
    ]
    if character.get("accessories"):
        parts.append(f"- Always wears: {_join(character.get('accessories'))}.")
    if props:
        parts.append(f"- Costume / props for this whole set (always present): {_join(props)}.")
    if character.get("consistency_anchors"):
        parts.append(f"- Never change: {_join(character.get('consistency_anchors'))}.")

    parts += [
        "",
        "THIS STICKER SHOWS:",
        f"- Expression / emotion: {item.get('expr', 'neutral')} ({item['label']}).",
    ]
    if action:
        parts.append(f"- Action / pose: {action}.")
    if caption:
        parts += [
            f'- Korean caption placed at the TOP of the image, ABOVE the character\'s head: "{caption}" — '
            "render EXACTLY these Korean characters in a bold rounded hand-lettered speech style, high contrast, "
            "clearly readable, positioned in the upper area above the character so it reads like what the character is saying. "
            "Leave enough empty space at the top for the text and keep the character in the lower-center. No other text. "
            "If Korean cannot be rendered cleanly, leave clear empty space at the top instead of garbled characters.",
        ]

    parts += [
        "",
        "FORMAT (hard requirements):",
        "- Fully transparent background (PNG alpha). No background color, no gradient, no cast shadow, no border/frame.",
        f"- {comp}, character centered, ~12% empty margin on all sides, whole character inside the frame (not cropped).",
        f"- Simple sticker illustration, clean and minimal, bold shapes, high contrast, readable when small (final size {w}×{h}px).",
        f"- One character only. {_join(character.get('negative'), 'no realistic style, no 3D render, no watermark')}.",
    ]
    return "\n".join(parts)


def build_reference_prompt(character: dict, style: str = "", props=None) -> str:
    """캐릭터 기준 시트(삼면도) 프롬프트 — 무료 웹에서 먼저 만들어 매 생성에 레퍼런스로 첨부하면 일관성↑."""
    parts = [
        f"Create a CHARACTER REFERENCE SHEET (model sheet / turnaround) of ONE {character.get('species_type', 'character')} — "
        f"{character.get('one_line_identity', 'a cute mascot character')}.",
        "",
        "Show the SAME character in three views side by side in one image:",
        "front view, 3/4 view, and side view — full body, relaxed neutral standing pose, "
        "identical size and proportions across all three.",
        "",
        "CHARACTER SPEC (this defines the character for ALL future drawings — keep it identical):",
        _art_line(character, style),
        f"- Exact colors: {_fmt_colors(character)}.",
        f"- Signature features (must appear): {_join(character.get('distinctive_features'), 'as in the reference')}.",
    ]
    if character.get("accessories"):
        parts.append(f"- Always wears: {_join(character.get('accessories'))}.")
    if props:
        parts.append(f"- Costume / props (always present): {_join(props)}.")
    parts += [
        "",
        "FORMAT: fully transparent background (PNG alpha) or flat plain white; clean flat lighting; "
        "neutral friendly expression; no text, no props, no background scenery. "
        "This sheet is the reference used to keep the character identical across every emoticon later.",
    ]
    return "\n".join(parts)


def build_prompts(character: dict, spec: Spec, style: str = "", props=None) -> list[dict]:
    out = []
    for i, item in enumerate(TAXONOMY[: spec.count], start=1):
        out.append({
            "id": i,
            "expression": item["label"],
            "message": item.get("text", ""),
            "prompt_text": build_one_prompt(character, item, spec, style, props),
        })
    return out


def _tax_line(item: dict) -> str:
    return f'{item["label"]} "{item["text"]}"' if item.get("text") else item["label"]


# --- 테마별 상황 풀 (매번 다른 조합을 위해 큰 풀에서 샘플링) --------------------
# THEME_LABELS 는 프론트 칩 라벨. THEME_POOLS 각 값은 상황 문자열 리스트.
THEME_LABELS = {
    "basic": "기본 감정", "daily": "일상", "love": "연애", "couple": "커플",
    "family": "가족", "work": "직장", "social": "친구·모임", "season": "시즌",
}
THEME_POOLS: dict[str, list[str]] = {"basic": [_tax_line(item) for item in TAXONOMY]}
_pools_path = os.path.join(os.path.dirname(__file__), "theme_pools.json")
if os.path.exists(_pools_path):
    with open(_pools_path, encoding="utf-8") as _f:
        THEME_POOLS.update(json.load(_f))  # daily/love/couple/family/work/social/season


# 페르소나별(타겟 상대) 풀 (theme -> {persona: [situations]})
_persona_path = os.path.join(os.path.dirname(__file__), "persona_pools.json")
PERSONA_POOLS: dict[str, dict[str, list[str]]] = {}
if os.path.exists(_persona_path):
    with open(_persona_path, encoding="utf-8") as _f:
        PERSONA_POOLS = json.load(_f)


def personas_for(theme: str) -> list[str]:
    """대테마의 중테마(페르소나) 목록. 없으면 빈 리스트."""
    return list(PERSONA_POOLS.get(theme, {}))


def sample_situations(theme: str, count: int, persona: str = "") -> list[str]:
    """해당 테마(+페르소나) 풀에서만 최대 count 개 샘플. 풀이 작으면 있는 만큼만 반환한다.
    다른 대테마·페르소나에 안 맞는 상황을 억지로 섞지 않는다(부족해도 채우지 않음)."""
    pool = PERSONA_POOLS.get(theme, {}).get(persona) if persona else None
    if not pool:
        pool = THEME_POOLS.get(theme) or THEME_POOLS["basic"]
    return random.sample(pool, min(count, len(pool)))


_CAP_RE = re.compile(r'["“”「『](.+?)["“”」』]')


def _parse_situation(line: str) -> dict:
    """유저 입력 한 줄 → 프롬프트 항목. 따옴표(" " 「」 『』) 안은 이미지에 넣을 한글 캡션."""
    line = line.strip()
    m = _CAP_RE.search(line)
    text = m.group(1).strip() if m else ""
    label = _CAP_RE.sub("", line).strip() or line
    return {"label": label, "expr": label, "action": "", "text": text}


def build_prompts_from_situations(character: dict, spec: Spec, situations: list[str], style: str = "", props=None) -> list[dict]:
    """유저가 직접 입력한 상황 목록 → 프롬프트. 개수는 유저가 정한 만큼."""
    out = []
    for i, raw in enumerate([s for s in situations if s.strip()], start=1):
        item = _parse_situation(raw)
        out.append({
            "id": i,
            "expression": item["label"],
            "message": item["text"],
            "prompt_text": build_one_prompt(character, item, spec, style, props),
        })
    return out


# --- 생성 프로바이더 심 (유일한 경계) -----------------------------------------
def _prompt_export(spec: Spec, sketch, character, situations, style, props) -> dict:
    if character is None:
        if sketch is None:
            raise ValueError("스케치 또는 캐릭터 정보가 필요합니다.")
        character = analyze_sketch(sketch)
    prompts = (build_prompts_from_situations(character, spec, situations, style, props) if situations
               else build_prompts(character, spec, style, props))
    return {
        "platform": spec.key,
        "count": spec.count,                      # 플랫폼 필요 개수(가이드용)
        "character": character,
        "spec_sheet": spec_sheet(spec),
        "reference_prompt": build_reference_prompt(character, style, props),  # 삼면도 기준 시트 프롬프트
        "prompts": prompts,
    }


_PROVIDERS = {"prompt_export": _prompt_export}
# v2: _PROVIDERS["auto_generate"] = _auto_generate  ← 함수 1개 + 이 한 줄이면 자동생성 추가


def generate_prompt_pack(spec: Spec, sketch=None, character: dict | None = None,
                         situations: list[str] | None = None, style: str = "", props=None) -> dict:
    """유일한 경계. {platform, count, character, spec_sheet, reference_prompt, prompts} 반환.
    - sketch 주어짐 → 비전으로 캐릭터 추출 후 프롬프트 작성.
    - character 주어짐 → 비전 생략, 프롬프트만 재작성(무비용).
    - situations 주어짐 → 고정 택소노미 대신 유저 입력 상황으로 프롬프트 작성.
    - style 주어짐 → 화풍 프리셋으로 아트 스타일 구절 대체.
    - props 주어짐 → 세트 전체 공통 의상/소품(영어 구절 리스트)을 프롬프트·삼면도에 추가.
    """
    provider = os.getenv("GENERATION_PROVIDER", "prompt_export")
    fn = _PROVIDERS.get(provider)
    if fn is None:
        raise ValueError(f"알 수 없는 생성 프로바이더: {provider}")
    return fn(spec, sketch, character, situations, style, props)


if __name__ == "__main__":
    # API 없이 프롬프트 조립만 자체검증
    from .specs import get_spec

    fake = {
        "name": "몽이", "species_type": "cat",
        "one_line_identity": "a round chubby cream-white kitten",
        "colors": [{"part": "body", "hex": "#FFF3E0", "name": "cream"},
                   {"part": "cheeks", "hex": "#FFB6C1", "name": "pink"}],
        "distinctive_features": ["heart-shaped ear tips", "tiny yellow scarf"],
        "accessories": ["tiny yellow scarf"],
        "art_style": "flat 2D kawaii sticker", "line": {"weight": "bold", "color": "#3a2e2e"},
        "shape_language": "rounded soft", "shading": "flat",
        "consistency_anchors": ["same 5-color palette", "2-head-tall ratio"],
        "negative": ["no 3D render", "no watermark"],
    }
    for key, n in [("naver_ogq", 24), ("kakao_static", 32), ("mini_static", 42)]:
        spec = get_spec(key)
        prompts = build_prompts(fake, spec)
        assert len(prompts) == n, f"{key}: {len(prompts)} != {n}"
        assert all(p["prompt_text"] for p in prompts)
        # 첫 항목엔 hex 색과 정체성이 박혀야 함(일관성 앵커)
        assert "#FFF3E0" in prompts[0]["prompt_text"]
        assert "cream-white kitten" in prompts[0]["prompt_text"]
        # 한글 캡션이 있는 항목은 프롬프트에 그 글자가 들어가야 함
        capped = [p for p in prompts if p["message"]]
        assert capped and capped[0]["message"] in capped[0]["prompt_text"]
    # 프로바이더 심: character 경로(무API)
    pack = _prompt_export(get_spec("mini_static"), None, fake, None, "", None)
    assert pack["count"] == 42 and len(pack["prompts"]) == 42
    # 삼면도 레퍼런스 프롬프트 — hex 색·특징 포함
    assert "REFERENCE SHEET" in pack["reference_prompt"] and "#FFF3E0" in pack["reference_prompt"]
    # 화풍 프리셋 — 지정 시 프롬프트·삼면도의 아트스타일 구절이 대체됨
    styled = _prompt_export(get_spec("kakao_static"), None, fake, None, "pixel", None)
    assert "pixel-art" in styled["prompts"][0]["prompt_text"]
    assert "pixel-art" in styled["reference_prompt"]
    assert "flat 2D kawaii" not in styled["prompts"][0]["prompt_text"]  # 원본 화풍 대체됨
    assert "#FFF3E0" in styled["prompts"][0]["prompt_text"]  # 색은 유지

    # 유저 상황 입력 → 캡션 파싱(따옴표) + 개수는 입력 줄 수
    sits = ['커피 마시며 행복해하기', '축하하기 "축하해!"', '비 오는 날 우산 쓰기', '  ']
    sp = build_prompts_from_situations(fake, get_spec("kakao_static"), sits)
    assert len(sp) == 3, "빈 줄 제외 3개"
    assert sp[1]["message"] == "축하해!" and sp[1]["expression"] == "축하하기"
    assert "축하해!" in sp[1]["prompt_text"]
    assert sp[0]["message"] == "" and "커피" in sp[0]["prompt_text"]
    pack2 = _prompt_export(get_spec("naver_ogq"), None, fake, sits, "", None)
    assert len(pack2["prompts"]) == 3  # 상황 개수만큼
    # 의상/소품 — 지정 시 프롬프트·삼면도에 착용 구절이 들어감
    pk = _prompt_export(get_spec("kakao_static"), None, fake, None, "", ["a santa hat", "a scarf"])
    assert "a santa hat" in pk["prompts"][0]["prompt_text"] and "a santa hat" in pk["reference_prompt"]

    # 테마 풀 샘플링
    for th in ("basic", "daily", "love", "couple", "family", "work", "social"):
        assert len(THEME_POOLS.get(th, [])) >= 24, f"{th} 풀이 너무 작다"
        assert len(sample_situations(th, 24)) == 24
    assert len(sample_situations("없는테마", 10)) == 10  # basic 폴백
    assert len(sample_situations("social", 999)) == len(THEME_POOLS["social"])  # 풀 전부
    # 샘플이 실제 프롬프트로 조립되는지
    wp = build_prompts_from_situations(fake, get_spec("kakao_static"), sample_situations("work", 32))
    assert len(wp) == 32 and all(p["prompt_text"] for p in wp)

    # 페르소나(중테마) 샘플링
    assert "엄마" in personas_for("family") and "상사" in personas_for("work")
    assert personas_for("basic") == []  # 페르소나 없는 테마
    fam = sample_situations("family", 32, "엄마")  # 풀(16)<32 → 있는 16개만, 전부 엄마 상황(안 채움)
    mom = set(PERSONA_POOLS["family"]["엄마"])
    assert len(fam) == 16 and all(s in mom for s in fam)
    sm = sample_situations("love", 10, "썸남")  # 풀(18)>=10 → 페르소나에서 10개
    assert len(sm) == 10 and all(s in set(PERSONA_POOLS["love"]["썸남"]) for s in sm)
    # 시즌+봄 → 전부 봄 상황만(기본 감정 안 섞임)
    spring = sample_situations("season", 42, "봄")
    assert all(s in set(PERSONA_POOLS["season"]["봄"]) for s in spring)
    assert not (set(spring) & set(THEME_POOLS["basic"])), "봄에 기본 감정이 섞이면 안 됨"

    # RGBA/P 스케치 전처리 — JPEG 저장 크래시(cannot write mode RGBA as JPEG) 방지
    from PIL import Image
    for mode in ("RGBA", "P", "LA"):
        prepped = _prep_for_vision(Image.new(mode, (1600, 1200)))
        assert prepped.mode == "RGB" and max(prepped.size) <= 1024
        image_to_part(prepped)  # 예외 없이 통과해야 함
    print("generate self-check OK")
