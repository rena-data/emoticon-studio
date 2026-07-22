"""인스타툰(인스타그램 캐러셀 웹툰) — 스토리 → 컷 분할(무료 Gemini) + 컷별 이미지 프롬프트.

이미지 생성은 앱 전체와 동일한 '프롬프트 내보내기' 무료 방식:
컷별 영어 프롬프트를 무료 웹(ChatGPT/Gemini)에 붙여넣어 유저가 직접 생성 → 다시 업로드해 캐러셀로 합성.
말풍선은 '자리만' — 한국어 대사는 텍스트로만 제공하고 이미지에 자동 렌더링하지 않는다."""
from google.genai import types

from .gemini_client import call_json
from .generate import ART_STYLES, _art_line, _fmt_colors, _join

MAX_PANELS = 10  # 인스타 캐러셀 한 게시물 최대 10장

_SPLIT_SYSTEM = (
    "너는 인스타그램 캐러셀 웹툰(인스타툰) 콘티 작가다. 주어진 이야기를 캐러셀 컷으로 나눈다.\n"
    "규칙:\n"
    "- 컷은 최대 {max}개. 기승전결(도입→전개→반전/절정→마무리)이 자연스럽게 흐르게.\n"
    "- 각 컷은 하나의 장면. scene 은 그림 그리기 좋게 구체적으로(영어, 배경·행동·감정 포함).\n"
    "- dialogue 는 말풍선에 들어갈 짧은 구어체 한국어 한 줄. 대사가 없는 컷은 빈 문자열.\n"
    'JSON 만 출력: {{"panels":[{{"scene":"...","dialogue":"..."}}]}}'
)


def _validate_panels(result: dict) -> None:
    panels = result.get("panels")
    if not isinstance(panels, list) or not panels:
        raise ValueError("컷 분할 결과가 비어 있습니다. 이야기를 조금 더 구체적으로 적어주세요.")
    for p in panels:
        if not isinstance(p, dict) or not p.get("scene"):
            raise ValueError("컷 형식이 올바르지 않습니다.")


def split_story(story: str, max_panels: int = MAX_PANELS) -> list[dict]:
    """이야기 텍스트 → [{scene, dialogue}] (무료 Gemini, 모델 폴백 + 키 이중화)."""
    if not story or not story.strip():
        raise ValueError("이야기를 입력해주세요.")
    max_panels = max(2, min(max_panels, MAX_PANELS))
    config = types.GenerateContentConfig(
        system_instruction=_SPLIT_SYSTEM.format(max=max_panels),
        response_mime_type="application/json",
        temperature=0.7,
    )
    result = call_json([f"이야기:\n{story.strip()}"], config, validate=_validate_panels)
    panels = result["panels"][:max_panels]
    for p in panels:
        p["dialogue"] = (p.get("dialogue") or "").strip()
    return panels


def _character_block(character, style: str, props) -> list[str]:
    """캐릭터 일관성 블록. character 는 분석 dict, 자유 텍스트, 또는 None 모두 허용."""
    if isinstance(character, dict) and character:
        block = [
            "MAIN CHARACTER (keep 100% identical across every panel):",
            _art_line(character, style),
            f"- Exact colors: {_fmt_colors(character)}.",
            f"- Signature features: {_join(character.get('distinctive_features'), 'as described')}.",
        ]
        if props:
            block.append(f"- Always present: {_join(props)}.")
        return block
    if isinstance(character, str) and character.strip():
        block = [f"MAIN CHARACTER (keep identical across every panel): {character.strip()}."]
        if style in ART_STYLES:
            block.append(f"- Art style: {ART_STYLES[style]}.")
        return block
    return []


def build_panel_prompt(character, panel: dict, index: int, total: int,
                       style: str = "", props=None) -> str:
    """컷 1개 → 무료 웹에 붙여넣을 세로 4:5 인스타툰 패널 프롬프트. 캐릭터 DNA 재사용으로 일관성 유지."""
    scene = panel.get("scene", "")
    dialogue = panel.get("dialogue", "")
    parts = [f"Instagram webtoon panel {index} of {total} — one vertical 4:5 comic frame (1080×1350)."]
    block = _character_block(character, style, props)
    if block:
        parts += ["", *block]
    parts += ["", "THIS PANEL SHOWS:", f"- Scene: {scene}."]
    if dialogue:
        parts.append(
            "- Leave a CLEAR EMPTY white rounded speech bubble near the character for a short Korean line "
            f'(will be added later by hand): "{dialogue}". Do NOT render any text inside — keep the bubble empty.'
        )
    parts += [
        "",
        "FORMAT:",
        "- Vertical 4:5 (1080×1350), single clean flat webtoon panel, soft solid background.",
        "- Character consistent with the other panels. Simple, readable, no watermark, no signature, no page border.",
    ]
    return "\n".join(parts)


def storyboard(story: str, character=None, style: str = "", props=None,
               max_panels: int = MAX_PANELS) -> dict:
    """이야기 → 컷별 {scene, dialogue, prompt} 묶음. story 엔드포인트가 그대로 반환."""
    panels = split_story(story, max_panels)
    total = len(panels)
    for i, p in enumerate(panels, 1):
        p["index"] = i
        p["prompt"] = build_panel_prompt(character, p, i, total, style, props)
    return {"count": total, "panels": panels}


if __name__ == "__main__":
    # API 없이 자체검증 — 프롬프트 빌더·검증 로직만 (Gemini 호출 제외)
    _validate_panels({"panels": [{"scene": "a cat waking up", "dialogue": "아 졸려"}]})
    try:
        _validate_panels({"panels": []})
        raise SystemExit("빈 panels 가 통과되면 안 됨")
    except ValueError:
        pass
    # dict 캐릭터
    char = {"distinctive_features": ["big ears"], "colors": [{"hex": "#fff", "name": "white"}]}
    p = build_panel_prompt(char, {"scene": "cat trips on a rug", "dialogue": "어어어"}, 2, 5, style="cute")
    assert "4:5" in p and "panel 2 of 5" in p and "MAIN CHARACTER" in p
    assert "EMPTY" in p and "어어어" in p  # 대사는 프롬프트에 있으나 '빈 말풍선' 지시와 함께
    # 자유 텍스트 캐릭터 + 대사 없는 컷
    p2 = build_panel_prompt("동글이라는 흰 강아지", {"scene": "walking home", "dialogue": ""}, 1, 3)
    assert "동글이라는 흰 강아지" in p2 and "EMPTY" not in p2
    # 캐릭터 없음
    p3 = build_panel_prompt(None, {"scene": "sunset", "dialogue": ""}, 3, 3)
    assert "MAIN CHARACTER" not in p3 and "4:5" in p3
    print("toon.py 자체검증 통과")
