"""카카오톡·라인·네이버 OGQ 이모티콘 심사 반려 사전 QA 리뷰어.

프롬프트 팩(슬롯 목록)과 선택적 이미지 규격 메타데이터를 분석해
표정 다양성, 감정 카테고리 밸런스, 텍스트 가독성·길이, 중복 콘셉트,
플랫폼 규격 준수 여부를 0~100점·등급(S/A/B/C)과 한국어 개선 제안으로 반환한다.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from .specs import Spec, get_spec

# 감정·상황 카테고리 키워드 사전 (메신저 심사 밸런스 진단용)
_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "positive": (
        "기쁨", "행복", "사랑", "축하", "최고", "뿌듯", "좋아", "하트", "웃", "설렘",
        "불금", "퇴근", "굿", "응원", "파이팅", "화이팅", "신남", "행복해", "happy", "love",
    ),
    "negative": (
        "슬픔", "울", "화남", "삐짐", "피곤", "졸림", "걱정", "심심", "월요병", "출근",
        "지침", "짜증", "우울", "힘들", "눈물", "실망", "angry", "sad", "tired",
    ),
    "reaction": (
        "놀람", "당황", "헐", "대박", "부끄", "웃음", "ㅋㅋ", "ㅎㅎ", "오잉", "멘붕",
        "충격", "깜짝", "궁금", "의문", "surprised", "shocked", "laugh",
    ),
    "daily_action": (
        "안녕", "감사", "고마", "미안", "죄송", "잘자", "밥", "커피", "콜", "OK", "오케이",
        "알겠", "기다려", "어디야", "수고", "부탁", "노노", "NO", "보고싶", "인사", "약속",
        "hello", "thanks", "sorry", "ok",
    ),
}

_CATEGORY_LABELS_KO = {
    "positive": "긍정·애정",
    "negative": "부정·피로",
    "reaction": "리액션·감탄",
    "daily_action": "일상·대화/인사",
}

# 자주 발생하는 동의어/표기 변형 정규화
_SYNONYM_MAP = {
    "화이팅": "파이팅",
    "홧팅": "파이팅",
    "오케이": "ok",
    "ㅇㅋ": "ok",
    "ㄱㅅ": "감사",
    "고마워": "감사",
    "감사합니다": "감사",
    "고맙습니다": "감사",
    "미안해": "미안",
    "죄송해": "미안",
    "죄송합니다": "미안",
    "사랑해": "사랑",
    "축하해": "축하",
    "축하합니다": "축하",
    "굿": "최고",
    "짱": "최고",
    "노노": "no",
    "안돼": "no",
}

_CLEAN_RE = re.compile(r"[^0-9a-zA-Z가-힣]+")


def _normalize_text(text: str) -> str:
    cleaned = _CLEAN_RE.sub("", (text or "").strip().lower())
    return _SYNONYM_MAP.get(cleaned, cleaned)


def _normalize_slots(slots: list[Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for idx, raw in enumerate(slots or [], start=1):
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                continue
            m = re.search(r'["“”「『](.+?)["“”」』]', text)
            msg = m.group(1).strip() if m else ""
            expr = re.sub(r'["“”「『].+?["“”」』]', "", text).strip() or text
            normalized.append({"id": idx, "expression": expr, "message": msg, "prompt_text": ""})
        elif isinstance(raw, dict):
            slot_id = raw.get("id", idx)
            try:
                slot_id = int(slot_id)
            except (TypeError, ValueError):
                slot_id = idx
            expr = str(raw.get("expression") or raw.get("label") or raw.get("expr") or "").strip()
            msg = str(raw.get("message") or raw.get("text") or raw.get("caption") or "").strip()
            prompt_text = str(raw.get("prompt_text") or "").strip()
            normalized.append({
                "id": slot_id,
                "expression": expr,
                "message": msg,
                "prompt_text": prompt_text,
            })
    return normalized


def _classify_slot(slot: dict[str, Any]) -> str:
    combined = f"{slot.get('expression', '')} {slot.get('message', '')}".lower()
    best_cat = "daily_action"
    best_hits = 0
    for cat, keywords in _CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw.lower() in combined)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    return best_cat


def _grade_from_score(score: int) -> str:
    if score >= 90:
        return "S"
    if score >= 80:
        return "A"
    if score >= 65:
        return "B"
    return "C"


def review_pack(
    slots: list[Any],
    platform: str | Spec = "kakao_static",
    *,
    image_specs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """프롬프트 팩/슬롯 목록과 선택적 이미지 규격 정보를 심사 기준으로 종합 진단."""
    spec = platform if isinstance(platform, Spec) else get_spec(platform)
    items = _normalize_slots(slots)
    slot_count = len(items)

    risks: list[dict[str, Any]] = []
    suggestions: list[str] = []

    if slot_count == 0:
        return {
            "platform": spec.key,
            "platform_label": spec.label,
            "score": 0,
            "grade": "C",
            "summary": "분석할 슬롯이 없습니다. 최소 1개 이상의 이모티콘 상황을 입력하세요.",
            "slot_count": 0,
            "expected_count": spec.count,
            "categories": [
                {"id": "expression_diversity", "label": "표정·감정 다양성", "score": 0, "max_score": 25, "status": "fail", "detail": "슬롯이 비어 있습니다."},
                {"id": "emotion_balance", "label": "감정 카테고리 밸런스", "score": 0, "max_score": 20, "status": "fail", "detail": "감정 분포를 계산할 수 없습니다."},
                {"id": "text_legibility", "label": "텍스트 가독성·길이", "score": 0, "max_score": 20, "status": "fail", "detail": "슬롯이 비어 있습니다."},
                {"id": "duplicate_concepts", "label": "중복 콘셉트 탐지", "score": 0, "max_score": 15, "status": "fail", "detail": "슬롯이 비어 있습니다."},
                {"id": "spec_compliance", "label": "플랫폼 규격 준수", "score": 0, "max_score": 20, "status": "fail", "detail": f"권장 {spec.count}개 중 0개입니다."},
            ],
            "risks": [
                {
                    "severity": "high",
                    "category": "spec_compliance",
                    "title": "슬롯 없음",
                    "detail": f"{spec.label} 제출을 위해 {spec.count}개 내외의 상황을 구성해주세요.",
                    "slots": [],
                }
            ],
            "suggestions": [f"테마 샘플링 또는 직접 입력으로 {spec.label} 권장 개수({spec.count}개)를 채워주세요."],
            "metrics": {
                "unique_expressions": 0,
                "duplicate_groups": [],
                "category_distribution": {k: 0 for k in _CATEGORY_KEYWORDS},
                "captioned_ratio": 0.0,
                "avg_caption_length": 0.0,
            },
        }

    # --- 1. 표정·감정 다양성 (25점) -------------------------------------------
    non_empty_exprs = [s for s in items if s["expression"]]
    norm_exprs = [_normalize_text(s["expression"]) for s in non_empty_exprs if _normalize_text(s["expression"])]
    unique_expr_count = len(set(norm_exprs))
    unique_ratio = unique_expr_count / slot_count if slot_count else 0.0
    empty_expr_slots = [s["id"] for s in items if not s["expression"]]

    div_score = round(25 * min(1.0, unique_ratio))
    if empty_expr_slots:
        div_score = max(0, div_score - min(10, len(empty_expr_slots) * 3))
        risks.append({
            "severity": "high",
            "category": "expression_diversity",
            "title": "표정 설명 누락 슬롯 발견",
            "detail": f"{len(empty_expr_slots)}개 슬롯에 표정/상황 설명이 비어 있습니다.",
            "slots": empty_expr_slots[:10],
        })
        suggestions.append("비어 있는 슬롯에 구체적인 표정·행동(예: 눈 반짝이며 박수, 시무룩하게 엎드림)을 추가하세요.")

    if unique_ratio < 0.75:
        risks.append({
            "severity": "high" if unique_ratio < 0.55 else "medium",
            "category": "expression_diversity",
            "title": "표정 다양성 부족",
            "detail": f"전체 {slot_count}개 중 고유 표정이 {unique_expr_count}개({round(unique_ratio * 100)}%)로 반복 비중이 높습니다.",
            "slots": [],
        })
        suggestions.append("유사한 표정이 반복되면 카카오·라인 심사에서 '구성 단조로움' 사유로 반려될 수 있습니다. 동적 포즈·소품 변화를 섞어주세요.")

    div_status = "pass" if div_score >= 21 else ("warn" if div_score >= 15 else "fail")

    # --- 2. 감정 카테고리 밸런스 (20점) ---------------------------------------
    cat_counts: Counter[str] = Counter(_classify_slot(s) for s in items)
    cat_dist = {k: cat_counts.get(k, 0) for k in _CATEGORY_KEYWORDS}
    covered_cats = sum(1 for v in cat_dist.values() if v > 0)
    max_share = max(cat_dist.values()) / slot_count if slot_count else 1.0

    bal_score = 20
    if slot_count >= 8:
        if covered_cats < 4:
            missing = [_CATEGORY_LABELS_KO[k] for k, v in cat_dist.items() if v == 0]
            bal_score -= (4 - covered_cats) * 4
            risks.append({
                "severity": "medium",
                "category": "emotion_balance",
                "title": "감정 카테고리 편중",
                "detail": f"누락된 대화 카테고리: {', '.join(missing)}.",
                "slots": [],
            })
            suggestions.append(f"실사용 빈도가 높은 {', '.join(missing)} 컷을 2~3개 보강하면 심사 통과율이 올라갑니다.")
        if max_share > 0.65:
            top_cat = max(cat_dist.items(), key=lambda kv: kv[1])[0]
            bal_score -= 5
            risks.append({
                "severity": "medium",
                "category": "emotion_balance",
                "title": f"{_CATEGORY_LABELS_KO[top_cat]} 비중 과다",
                "detail": f"전체의 {round(max_share * 100)}%가 '{_CATEGORY_LABELS_KO[top_cat]}'에 몰려 있습니다.",
                "slots": [],
            })
            suggestions.append(f"'{_CATEGORY_LABELS_KO[top_cat]}' 슬롯 일부를 인사/리액션/위로 컷으로 교체해 대화 활용도를 넓혀주세요.")
    else:
        # 소량 세트(예: 텔레그램 8 미만)는 커버리지 기준 완화
        if covered_cats == 1 and slot_count >= 4:
            bal_score -= 6
            suggestions.append("작은 세트라도 긍정·리액션·일상 인사를 고루 섞어주세요.")

    bal_score = max(0, min(20, bal_score))
    bal_status = "pass" if bal_score >= 16 else ("warn" if bal_score >= 11 else "fail")

    # --- 3. 텍스트 가독성·길이 (20점) -----------------------------------------
    captioned = [s for s in items if s["message"]]
    captioned_ratio = len(captioned) / slot_count if slot_count else 0.0
    cap_lengths = [len(s["message"]) for s in captioned]
    avg_cap_len = round(sum(cap_lengths) / len(cap_lengths), 1) if cap_lengths else 0.0

    # 180px(미니/라인이모티콘)는 5자, 일반 360px+는 7자 초과 시 가독성 리스크
    is_small_canvas = min(spec.canvas) <= 200
    hard_limit = 6 if is_small_canvas else 9
    warn_limit = 4 if is_small_canvas else 6

    too_long_slots = [s["id"] for s in captioned if len(s["message"]) > hard_limit]
    mild_long_slots = [s["id"] for s in captioned if warn_limit < len(s["message"]) <= hard_limit]

    text_score = 20
    if too_long_slots:
        text_score -= min(12, len(too_long_slots) * 3)
        risks.append({
            "severity": "high",
            "category": "text_legibility",
            "title": "말풍선/캡션 텍스트 과다 길이",
            "detail": f"{len(too_long_slots)}개 슬롯의 문구가 {hard_limit}자를 초과해 {spec.canvas[0]}×{spec.canvas[1]}px 채팅방에서 뭉개질 위험이 있습니다.",
            "slots": too_long_slots[:10],
        })
        suggestions.append(f"{spec.label}({spec.canvas[0]}×{spec.canvas[1]}px) 기준 텍스트는 {warn_limit}~{hard_limit}자 이내 짧은 구어체로 압축하세요.")
    elif mild_long_slots and len(mild_long_slots) > max(2, slot_count // 4):
        text_score -= 3
        suggestions.append(f"긴 문구 슬롯({len(mild_long_slots)}개)은 2줄 분할 또는 4~6자 축약을 권장합니다.")

    # 미니콘/작은 캔버스인데 텍스트 비율이 지나치게 높으면 경고
    if is_small_canvas and captioned_ratio > 0.7 and slot_count >= 8:
        text_score -= 4
        risks.append({
            "severity": "medium",
            "category": "text_legibility",
            "title": "소형 캔버스 텍스트 비중 과다",
            "detail": f"180px 소형 규격에서 텍스트 포함 비율이 {round(captioned_ratio * 100)}%입니다.",
            "slots": [],
        })
        suggestions.append("미니 이모티콘은 텍스트 없는 표정 중심 컷을 40% 이상 배치하면 가독성이 크게 좋아집니다.")

    text_score = max(0, min(20, text_score))
    text_status = "pass" if text_score >= 16 else ("warn" if text_score >= 11 else "fail")

    # --- 4. 중복 콘셉트 탐지 (15점) -------------------------------------------
    concept_groups: dict[str, list[int]] = defaultdict(list)
    for s in items:
        key_expr = _normalize_text(s["expression"])
        key_msg = _normalize_text(s["message"])
        # 캡션이 있으면 캡션+표정, 없으면 표정 기준
        concept_key = key_msg if key_msg and len(key_msg) >= 2 else key_expr
        if concept_key:
            concept_groups[concept_key].append(s["id"])

    duplicate_groups = [ids for ids in concept_groups.values() if len(ids) > 1]
    dup_extra_count = sum(len(g) - 1 for g in duplicate_groups)
    dup_score = max(0, 15 - dup_extra_count * 4)

    if duplicate_groups:
        flat_dup = [sid for g in duplicate_groups for sid in g]
        risks.append({
            "severity": "high" if dup_extra_count >= 3 else "medium",
            "category": "duplicate_concepts",
            "title": "중복·유사 콘셉트 슬롯 감지",
            "detail": f"{len(duplicate_groups)}개 그룹({dup_extra_count}개 중복)에서 동일하거나 유사한 감정/문구가 겹칩니다.",
            "slots": flat_dup[:12],
        })
        suggestions.append("중복되는 슬롯(예: 파이팅/화이팅, 고마워/감사합니다)은 하나만 남기고 새 상황으로 교체하세요.")

    dup_status = "pass" if dup_score >= 13 else ("warn" if dup_score >= 8 else "fail")

    # --- 5. 플랫폼 규격 준수 (20점) -------------------------------------------
    spec_score = 20
    count_diff = abs(slot_count - spec.count)
    if count_diff == 0:
        spec_detail = f"세트 개수({slot_count}개)가 {spec.label} 권장 규격({spec.count}개)과 정확히 일치합니다."
    elif slot_count < spec.count:
        shortage_ratio = count_diff / max(1, spec.count)
        spec_score -= min(12, max(4, round(shortage_ratio * 15)))
        spec_detail = f"현재 {slot_count}개로 {spec.label} 제출 기준({spec.count}개)보다 {count_diff}개 부족합니다."
        risks.append({
            "severity": "high" if count_diff >= 4 else "medium",
            "category": "spec_compliance",
            "title": "제출 개수 부족",
            "detail": spec_detail,
            "slots": [],
        })
        suggestions.append(f"{spec.label} 제출 규격에 맞춰 {count_diff}개 슬롯을 추가 구성하세요.")
    else:
        spec_score -= min(8, max(3, count_diff))
        spec_detail = f"현재 {slot_count}개로 {spec.label} 권장 개수({spec.count}개)를 {count_diff}개 초과합니다."
        risks.append({
            "severity": "low",
            "category": "spec_compliance",
            "title": "권장 개수 초과",
            "detail": spec_detail,
            "slots": [],
        })
        suggestions.append(f"제출 전 상위 {spec.count}개 핵심 컷으로 추려 납품 세트를 정리하세요.")

    # 선택적 이미지 규격 메타 검사 (image_specs 전달 시)
    if image_specs:
        bad_dim = 0
        bad_size = 0
        bad_alpha = 0
        bad_dpi = 0
        for img_meta in image_specs:
            if not isinstance(img_meta, dict):
                continue
            w = img_meta.get("width")
            h = img_meta.get("height")
            if w is not None and h is not None and (int(w), int(h)) != spec.canvas:
                bad_dim += 1
            sb = img_meta.get("size_bytes")
            if sb is not None and spec.max_bytes is not None and int(sb) > spec.max_bytes:
                bad_size += 1
            if img_meta.get("has_alpha") is False:
                bad_alpha += 1
            dpi = img_meta.get("dpi")
            if dpi is not None and int(dpi) < spec.dpi:
                bad_dpi += 1

        if bad_dim:
            spec_score -= min(6, bad_dim * 2)
            risks.append({
                "severity": "high",
                "category": "spec_compliance",
                "title": "이미지 캔버스 규격 불일치",
                "detail": f"{bad_dim}개 이미지가 {spec.canvas[0]}×{spec.canvas[1]}px 규격과 다릅니다.",
                "slots": [],
            })
            suggestions.append("규격 변환 또는 1클릭 최적화 도구로 모든 이미지를 플랫폼 캔버스 크기에 맞추세요.")
        if bad_size:
            spec_score -= min(5, bad_size * 2)
            risks.append({
                "severity": "high",
                "category": "spec_compliance",
                "title": "파일 용량 상한 초과",
                "detail": f"{bad_size}개 이미지가 장당 용량 상한({(spec.max_bytes or 0) // 1024}KB)을 초과했습니다.",
                "slots": [],
            })
            suggestions.append("PNG 팔레트 최적화(1클릭 규격 보정)로 장당 용량을 기준 이내로 줄이세요.")
        if bad_alpha:
            spec_score -= min(6, bad_alpha * 3)
            risks.append({
                "severity": "high",
                "category": "spec_compliance",
                "title": "투명 배경(Alpha) 누락",
                "detail": f"{bad_alpha}개 이미지에 투명 배경이 없습니다.",
                "slots": [],
            })
            suggestions.append("배경 제거 도구로 흰/단색 배경을 투명 RGBA PNG로 변환하세요.")
        if bad_dpi:
            spec_score -= min(3, bad_dpi)
            risks.append({
                "severity": "low",
                "category": "spec_compliance",
                "title": "DPI 메타데이터 미달",
                "detail": f"{bad_dpi}개 이미지가 최소 {spec.dpi}dpi 기준 미만입니다.",
                "slots": [],
            })

    spec_score = max(0, min(20, spec_score))
    spec_status = "pass" if spec_score >= 17 else ("warn" if spec_score >= 12 else "fail")

    total_score = max(0, min(100, div_score + bal_score + text_score + dup_score + spec_score))
    grade = _grade_from_score(total_score)

    if not suggestions:
        suggestions.append("전반적인 구성·가독성·규격 균형이 우수합니다. 다크모드 배경에서 외곽선 가독성만 최종 확인 후 제출하세요.")

    summary_map = {
        "S": f"{spec.label} 심사 통과 가능성이 매우 높은 탄탄한 구성입니다.",
        "A": f"{spec.label} 심사 기준을 대부분 충족합니다. 소소한 개선점만 다듬으면 바로 제출 가능합니다.",
        "B": f"{spec.label} 제출 전 중복·밸런스 또는 규격 보완이 권장됩니다.",
        "C": f"{spec.label} 심사 반려 위험이 높습니다. 아래 핵심 리스크를 먼저 수정해주세요.",
    }

    categories = [
        {
            "id": "expression_diversity",
            "label": "표정·감정 다양성",
            "score": div_score,
            "max_score": 25,
            "status": div_status,
            "detail": f"고유 표정 {unique_expr_count}/{slot_count}개 ({round(unique_ratio * 100)}%)",
        },
        {
            "id": "emotion_balance",
            "label": "감정 카테고리 밸런스",
            "score": bal_score,
            "max_score": 20,
            "status": bal_status,
            "detail": f"4대 대화 영역 중 {covered_cats}개 커버 (최대 비중 {round(max_share * 100)}%)",
        },
        {
            "id": "text_legibility",
            "label": "텍스트 가독성·길이",
            "score": text_score,
            "max_score": 20,
            "status": text_status,
            "detail": f"텍스트 포함 {len(captioned)}개 · 평균 {avg_cap_len}자 (권장 ≤{hard_limit}자)",
        },
        {
            "id": "duplicate_concepts",
            "label": "중복 콘셉트 탐지",
            "score": dup_score,
            "max_score": 15,
            "status": dup_status,
            "detail": "중복 콘셉트 없음" if not duplicate_groups else f"중복 그룹 {len(duplicate_groups)}건 ({dup_extra_count}개 겹침)",
        },
        {
            "id": "spec_compliance",
            "label": "플랫폼 규격 준수",
            "score": spec_score,
            "max_score": 20,
            "status": spec_status,
            "detail": spec_detail,
        },
    ]

    return {
        "platform": spec.key,
        "platform_label": spec.label,
        "score": total_score,
        "grade": grade,
        "summary": summary_map[grade],
        "slot_count": slot_count,
        "expected_count": spec.count,
        "categories": categories,
        "risks": risks,
        "suggestions": suggestions,
        "metrics": {
            "unique_expressions": unique_expr_count,
            "duplicate_groups": duplicate_groups,
            "category_distribution": cat_dist,
            "captioned_ratio": round(captioned_ratio, 3),
            "avg_caption_length": avg_cap_len,
        },
    }
