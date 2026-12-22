"""emoticon/gemini_client.py, generate.py, toon.py 모킹/오프라인 테스트."""

import json
from types import SimpleNamespace

import pytest
from conftest import SAMPLE_CHARACTER
from PIL import Image

from emoticon import gemini_client, generate, toon
from emoticon.specs import get_spec


# --- gemini_client.parse_json_response ---------------------------------------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('설명 텍스트\n{"a": 1}\n마무리', {"a": 1}),
        ('{"a": 1, "b": [2,],}', {"a": 1, "b": [2]}),
        ('{"a": 1 // 라인 주석\n}', {"a": 1}),
    ],
)
def test_parse_json_response_variants(raw, expected):
    assert gemini_client.parse_json_response(raw) == expected


def test_parse_json_response_empty_or_none_raises():
    with pytest.raises(json.JSONDecodeError):
        gemini_client.parse_json_response(None)
    with pytest.raises(json.JSONDecodeError):
        gemini_client.parse_json_response("")


def test_call_json_fallback_and_key_rotation(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "key-main")
    monkeypatch.setenv("GOOGLE_API_KEY_BACKUP", "key-backup")
    monkeypatch.setattr(gemini_client, "RETRY_DELAY", 0)
    monkeypatch.setattr(gemini_client, "MAX_RETRIES", 1)
    monkeypatch.setattr(gemini_client, "_current_key_index", 0)

    seen: list[tuple[str, str]] = []

    class FakeModels:
        def __init__(self, api_key: str):
            self.api_key = api_key

        def generate_content(self, *, model, contents, config):
            seen.append((self.api_key, model))
            if len(seen) == 1:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return SimpleNamespace(text='{"ok": true}')

    class FakeClient:
        def __init__(self, api_key: str):
            self.models = FakeModels(api_key)

    monkeypatch.setattr(gemini_client.genai, "Client", FakeClient)

    result = gemini_client.call_json(["prompt"], config={})
    assert result == {"ok": True}
    assert seen[0][0] == "key-main"
    assert seen[1][0] == "key-backup"
    assert seen[0][1] != seen[1][1]


def test_call_json_validation_error_propagates_immediately(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "key-main")
    monkeypatch.setattr(gemini_client, "RETRY_DELAY", 0)
    calls = 0

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            nonlocal calls
            calls += 1
            return SimpleNamespace(text='{"no_character": true, "reason": "배경만 있음"}')

    monkeypatch.setattr(gemini_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    with pytest.raises(ValueError, match="배경만 있음"):
        gemini_client.call_json(["p"], config={}, validate=generate._validate_character)
    assert calls == 1  # 검증 실패는 재시도 없이 즉시 전파


# --- generate.py -------------------------------------------------------------
def test_analyze_sketch_mocked(monkeypatch):
    captured = {}

    def fake_call_json(contents, config, validate=None):
        captured["contents"] = contents
        if validate:
            validate(SAMPLE_CHARACTER)
        return SAMPLE_CHARACTER

    monkeypatch.setattr(generate, "call_json", fake_call_json)
    sketch = Image.new("RGBA", (1600, 1200), (255, 255, 255, 255))
    result = generate.analyze_sketch(sketch)
    assert result["name"] == "몽이"
    assert len(captured["contents"]) == 2


def test_generate_prompt_pack_character_style_props_and_situations():
    spec = get_spec("kakao_static")
    pack = generate.generate_prompt_pack(
        spec,
        character=SAMPLE_CHARACTER,
        style="pixel",
        props=["a red scarf"],
    )
    assert pack["platform"] == "kakao_static"
    assert pack["count"] == 32
    assert len(pack["prompts"]) == 32
    assert "pixel-art" in pack["prompts"][0]["prompt_text"]
    assert "pixel-art" in pack["reference_prompt"]
    assert "a red scarf" in pack["prompts"][0]["prompt_text"]
    assert "#FFF3E0" in pack["prompts"][0]["prompt_text"]

    sits = ['커피 마시기', '축하하기 "축하해!"', '감사 「고마워」', "   "]
    pack2 = generate.generate_prompt_pack(get_spec("naver_ogq"), character=SAMPLE_CHARACTER, situations=sits)
    assert len(pack2["prompts"]) == 3
    assert pack2["prompts"][1]["message"] == "축하해!"
    assert pack2["prompts"][2]["message"] == "고마워"


def test_theme_and_persona_sampling():
    assert "엄마" in generate.personas_for("family")
    assert generate.personas_for("basic") == []
    sampled = generate.sample_situations("work", 15)
    assert len(sampled) == 15
    assert len(set(sampled)) == 15
    fallback = generate.sample_situations("unknown_theme", 10)
    assert len(fallback) == 10


def test_build_image_prompt():
    p = generate.build_image_prompt("귀여운 고양이", style="watercolor", details="햇살 배경")
    assert "귀여운 고양이" in p
    assert "watercolor" in p
    assert "햇살 배경" in p


# --- toon.py -----------------------------------------------------------------
def test_toon_storyboard_mocked(monkeypatch):
    def fake_call_json(contents, config, validate=None):
        res = {
            "panels": [
                {"scene": "a sleepy cat waking up", "dialogue": "아 졸려"},
                {"scene": "cat drinking coffee", "dialogue": ""},
            ]
        }
        if validate:
            validate(res)
        return res

    monkeypatch.setattr(toon, "call_json", fake_call_json)
    board = toon.storyboard("아침 출근 이야기", character=SAMPLE_CHARACTER, style="cute", max_panels=4)
    assert board["count"] == 2
    assert board["panels"][0]["index"] == 1
    assert "EMPTY" in board["panels"][0]["prompt"]
    assert "아 졸려" in board["panels"][0]["prompt"]
    assert "EMPTY" not in board["panels"][1]["prompt"]
    assert "MAIN CHARACTER" in board["panels"][0]["prompt"]
