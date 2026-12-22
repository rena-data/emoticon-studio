"""Google Gemini 공용 클라이언트: 모델 폴백 체인 + API 키 이중화 + 견고한 JSON 파싱.

color_analyzer / fashion_matcher 가 공유한다. 프롬프트 구성과 결과 검증은 각 호출부 담당.
"""

import io
import json
import logging
import os
import re
import time

from google import genai
from google.genai import types
from PIL import Image

logger = logging.getLogger(__name__)

# 모델 폴백 체인: 1순위부터 시도, 실패 시 다음 모델로
MODEL_CHAIN = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-3-flash-preview",
]

MAX_RETRIES = 2
RETRY_DELAY = 3

_current_key_index = 0


def _get_api_keys():
    keys = []
    main = os.getenv("GOOGLE_API_KEY")
    backup = os.getenv("GOOGLE_API_KEY_BACKUP")
    if main:
        keys.append(main)
    if backup:
        keys.append(backup)
    if not keys:
        raise ValueError("GOOGLE_API_KEY 환경변수가 설정되지 않았습니다.")
    return keys


def _get_client():
    global _current_key_index
    keys = _get_api_keys()
    _current_key_index = _current_key_index % len(keys)
    return genai.Client(api_key=keys[_current_key_index])


def _switch_key():
    global _current_key_index
    keys = _get_api_keys()
    if len(keys) > 1:
        _current_key_index = (_current_key_index + 1) % len(keys)


def image_to_part(image: Image.Image) -> types.Part:
    buf = io.BytesIO()
    image.save(buf, format="JPEG")
    return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")


def parse_json_response(text: str | None) -> dict:
    """LLM 응답에서 JSON 추출: 코드펜스 제거 → 직접 파싱 → 객체 추출 → 흔한 오류 정리."""
    if not text or not isinstance(text, str):
        raise json.JSONDecodeError("빈 LLM 응답", "", 0)
    text = text.strip()
    # 마크다운 코드펜스 제거
    if text.startswith("```"):
        lines = text.split("\n")
        # 끝에 ```가 있으면 제거, 없으면 마지막 줄 유지
        end = -1 if lines[-1].strip().startswith("```") else len(lines)
        text = "\n".join(lines[1:end])

    # 1차: 직접 파싱 시도
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 2차: JSON 객체 부분만 추출 (앞뒤 텍스트 제거)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = text[start:end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    # 3차: 흔한 LLM JSON 오류 정리 후 재시도
    if start != -1 and end != -1:
        cleaned = text[start:end + 1]
        # 한 줄 주석 제거 (// ...)
        cleaned = re.sub(r'//[^\n]*', '', cleaned)
        # 닫는 괄호/대괄호 앞 trailing comma 제거
        cleaned = re.sub(r',\s*([}\]])', r'\1', cleaned)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

    # 모두 실패 시 원본으로 에러 발생 (디버깅용)
    return json.loads(text)


def call_json(contents, config, validate=None) -> dict:
    """모델 폴백 체인 + 키 이중화로 Gemini 호출 후 JSON dict 반환.

    contents/config 는 호출부가 구성(프롬프트·시스템 지시·이미지 등).
    validate(result) 콜백은 성공 결과 검증용 — ValueError 를 던지면 재시도 없이 즉시 전파.
    """
    last_err = None
    for model in MODEL_CHAIN:
        for attempt in range(MAX_RETRIES):
            try:
                client = _get_client()
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
                result = parse_json_response(response.text)
                if validate:
                    validate(result)
                return result

            except json.JSONDecodeError as e:
                last_err = e
                logger.warning("Gemini JSON parse failed (model=%s, attempt=%d): %s", model, attempt + 1, e)
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY)
                    continue
                break  # JSON 파싱 실패는 재시도/다음 모델로
            except ValueError:
                raise  # 검증 실패(얼굴 없음, 필드 누락 등)는 즉시 에러
            except Exception as e:
                last_err = e
                err_str = str(e)
                logger.warning("Gemini request failed (model=%s, attempt=%d): %s", model, attempt + 1, err_str)
                if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    _switch_key()
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY)
                    continue
                break  # 이 모델 포기, 다음 모델로

    raise last_err or Exception("모든 AI 모델이 응답하지 않습니다. 잠시 후 다시 시도해주세요.")


if __name__ == "__main__":
    # parse_json_response 자체 검증 (가장 깨지기 쉬운 로직)
    assert parse_json_response('{"a": 1}') == {"a": 1}
    assert parse_json_response('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_response('설명 텍스트\n{"a": 1}\n마무리') == {"a": 1}
    assert parse_json_response('{"a": 1, "b": [2,],}') == {"a": 1, "b": [2]}  # trailing comma
    assert parse_json_response('{"a": 1 // 주석\n}') == {"a": 1}  # 라인 주석
    print("gemini_client self-check OK")
