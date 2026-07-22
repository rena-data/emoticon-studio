"""플랫폼별 이모티콘 규격 레지스트리 — 이 프로젝트의 단일 소스 오브 트루스.

⚠️ 여기가 유일한 "캘리브레이션 노브"다. 캔버스 크기·개수·대표/탭 규격·용량 제한을
바꾸려면 이 파일의 딕셔너리 한 줄만 고치면 코드 전체에 전파된다.
다른 어떤 모듈도 픽셀 값을 하드코딩하지 않는다.

출처(2025~2026 확인):
- 네이버 OGQ: creators.ogq.me/guides/contents/sticker (공식 페이지 확인)
  24종 @ 740×640, 대표 240×240, 탭 96×74, PNG·투명·RGB·72dpi 이상·장당 ≤1MB
- 카톡 정지/미니: emoticonstudio.kakao.com (JS SPA라 자동조회 불가) — 공식 발표 +
  다수 교차검증. 정지 32 @ 360×360, 미니 42 @ 180×180, PNG·투명·72dpi·RGB.
  창작자는 제안 단계에서 대표/탭을 제출하지 않음(상품화 단계에서 카카오와 함께 제작).
  ⚠️ 출시 전 카톡 스튜디오 라이브 가이드에서 장당 용량 제한 등 최종 재확인 권장.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Spec:
    key: str
    label: str
    count: int
    canvas: tuple[int, int]          # (width, height)
    dpi: int = 72
    margin: float = 0.92             # 캔버스 대비 콘텐츠 최대 비율(사방 여백 확보)
    naming: str = "{i:02d}.png"      # 개별 파일 네이밍 (1-based)
    main: tuple[int, int] | None = None   # 대표 이미지 규격 (없으면 미생성)
    tab: tuple[int, int] | None = None    # 탭 이미지 규격 (없으면 미생성)
    max_bytes: int | None = None          # 장당 용량 상한 (없으면 제한 없음)
    notes: str = ""


PLATFORMS: dict[str, Spec] = {
    "naver_ogq": Spec(
        key="naver_ogq", label="네이버 OGQ 스티커", count=24, canvas=(740, 640),
        main=(240, 240), tab=(96, 74), max_bytes=1024 * 1024,
        notes="PNG·투명 배경·RGB·72dpi 이상·장당 1MB 이하. 대표(240×240)·탭(96×74) 필수.",
    ),
    "kakao_static": Spec(
        key="kakao_static", label="카카오톡 이모티콘(멈춰있는)", count=32, canvas=(360, 360),
        max_bytes=150 * 1024, tab=(78, 78),
        notes="[공식] 이모티콘 32장·360×360·PNG·투명·72dpi·RGB·장당 150KB 이하 + 아이콘 78×78·16KB. "
              "대표는 32장 중 1개 선택. 공유 이미지 600×166·500KB 별도. 텍스트엔 다크모드용 흰 아웃라인 권장.",
    ),
    "kakao_animated": Spec(
        key="kakao_animated", label="카카오톡 이모티콘(움직이는)", count=24, canvas=(360, 360), tab=(78, 78),
        notes="[공식] 24장·360×360. 제안: 움직이는 GIF 3개(흰 배경·24프레임 이하)+멈춘 PNG 21개(투명), 최종 납품은 WebP. "
              "장당 용량 상한은 공식 미확정(제출 전 카톡 스튜디오 재확인). 여기선 정지 프레임 24개를 360×360으로 맞추는 용도.",
    ),
    "mini_static": Spec(
        key="mini_static", label="카카오 미니 이모티콘(멈춰있는)", count=42, canvas=(180, 180), max_bytes=100 * 1024,
        notes="[공식] 42장·180×180·PNG·투명·72dpi·RGB·장당 100KB 이하. 대표는 미니 4개 선택, 아이콘은 미니 1개 선택. "
              "공유 이미지 600×166·500KB 별도. 다양한 채팅 배경색에서 가독성 확인 권장.",
    ),
    "kakao_big": Spec(
        key="kakao_big", label="카카오톡 큰 이모티콘", count=16, canvas=(540, 540), max_bytes=1024 * 1024, tab=(78, 78),
        notes="[공식] 16장·540×540(정사각, 또는 300×540 세로·540×300 가로)·WebP 애니메이션·1MB 이하·24프레임·4회 반복 "
              "+ 아이콘 78×78. 움직이는 WebP 3개 필수. 여기선 정지 프레임을 540×540으로 맞추는 용도.",
    ),
    "telegram": Spec(
        key="telegram", label="텔레그램 스티커", count=8, canvas=(512, 512), max_bytes=512 * 1024,
        notes="512×512 PNG(투명)·장당 512KB 이하. 세트 크기 자유(기본 8장).",
    ),
    "slack": Spec(
        key="slack", label="슬랙 이모지", count=12, canvas=(128, 128), max_bytes=128 * 1024,
        notes="128×128 PNG(투명)·장당 128KB 이하. 개별 커스텀 이모지.",
    ),
    "line_sticker": Spec(
        key="line_sticker", label="라인 스티커", count=24, canvas=(370, 320),
        main=(240, 240), tab=(96, 74), max_bytes=1024 * 1024,
        notes="[공식] 한 세트 8·16·24·32·40종 중 택(기본 24). 이미지 최대 370×320px·PNG·투명·RGB·72dpi·장당 1MB 이하. "
              "메인 240×240·탭 96×74. 최대 크기 안에서 가능한 크게, 가장자리 약 10px 여백 권장.",
    ),
    "line_emoji": Spec(
        key="line_emoji", label="라인 이모티콘", count=24, canvas=(180, 180),
        tab=(96, 74), max_bytes=1024 * 1024,
        notes="[공식] 한 세트 8~40개(기본 24). 180×180px·PNG·투명·RGB·72dpi·장당 1MB 이하·제출 ZIP 20MB 미만. 탭 96×74.",
    ),
    "canva": Spec(
        key="canva", label="미리캔버스·캔바 (1080²)", count=24, canvas=(1080, 1080),
        notes="1080×1080 고해상 투명 PNG. 미리캔버스·캔바 등 디자인 툴에 올려 쓰는 이미지 소스(개수 무관).",
    ),
}


def get_spec(key: str) -> Spec:
    spec = PLATFORMS.get(key)
    if spec is None:
        raise ValueError(f"알 수 없는 플랫폼: {key!r} (가능: {', '.join(PLATFORMS)})")
    return spec


def spec_sheet(spec: Spec) -> dict:
    """프론트에 보여줄 사람이 읽는 규격표."""
    w, h = spec.canvas
    sheet = {
        "platform": spec.label,
        "count": spec.count,
        "canvas": f"{w}×{h}px",
        "dpi": spec.dpi,
        "format": "PNG (투명 배경)",
        "notes": spec.notes,
    }
    if spec.main:
        sheet["main"] = f"{spec.main[0]}×{spec.main[1]}px"
    if spec.tab:
        sheet["tab"] = f"{spec.tab[0]}×{spec.tab[1]}px"
    if spec.max_bytes:
        sheet["max_size"] = f"{spec.max_bytes // 1024}KB/장"
    return sheet


if __name__ == "__main__":
    # 무결성 자체검증 — 규격이 깨지면 여기서 걸린다
    assert {"naver_ogq", "kakao_static", "mini_static", "telegram", "slack"} <= set(PLATFORMS)
    assert PLATFORMS["naver_ogq"].count == 24 and PLATFORMS["naver_ogq"].canvas == (740, 640)
    assert PLATFORMS["kakao_static"].count == 32 and PLATFORMS["kakao_static"].canvas == (360, 360)
    assert PLATFORMS["kakao_static"].max_bytes == 150 * 1024 and PLATFORMS["kakao_static"].tab == (78, 78)
    assert PLATFORMS["mini_static"].count == 42 and PLATFORMS["mini_static"].canvas == (180, 180)
    assert PLATFORMS["mini_static"].max_bytes == 100 * 1024
    assert PLATFORMS["kakao_big"].canvas == (540, 540) and PLATFORMS["kakao_big"].count == 16
    assert PLATFORMS["kakao_animated"].canvas == (360, 360) and PLATFORMS["kakao_animated"].count == 24
    assert PLATFORMS["line_sticker"].canvas == (370, 320) and PLATFORMS["line_sticker"].count == 24
    assert PLATFORMS["line_emoji"].canvas == (180, 180) and PLATFORMS["line_emoji"].tab == (96, 74)
    assert PLATFORMS["telegram"].canvas == (512, 512) and PLATFORMS["slack"].canvas == (128, 128)
    assert PLATFORMS["naver_ogq"].main == (240, 240) and PLATFORMS["naver_ogq"].tab == (96, 74)
    assert PLATFORMS["kakao_static"].main is None and PLATFORMS["mini_static"].tab is None
    for s in PLATFORMS.values():
        assert 0.5 <= s.margin <= 1.0
        assert s.naming.format(i=7) == "07.png"
        assert get_spec(s.key) is s
    try:
        get_spec("nope")
    except ValueError:
        pass
    else:
        raise AssertionError("get_spec 는 알 수 없는 키에 ValueError 를 던져야 한다")
    print("specs self-check OK")
