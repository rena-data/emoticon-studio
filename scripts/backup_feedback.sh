#!/usr/bin/env bash
# 피드백 백업 — data/feedback.jsonl 을 날짜별 사본으로 복사.
# cron 등록 예: 0 3 * * * /경로/scripts/backup_feedback.sh   (매일 새벽 3시)
# 원격 백업이 필요하면 아래 cp 뒤에 rclone/aws s3 cp 등을 추가하세요.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$DIR/data/feedback.jsonl"
DEST="$DIR/data/backups"
if [ ! -f "$SRC" ]; then
  echo "백업할 피드백 파일이 없습니다: $SRC"
  exit 0
fi
mkdir -p "$DEST"
STAMP="$(date +%Y%m%d-%H%M%S)"
cp "$SRC" "$DEST/feedback-$STAMP.jsonl"
# 최근 30개만 보관 (오래된 백업 정리)
ls -1t "$DEST"/feedback-*.jsonl 2>/dev/null | tail -n +31 | xargs -r rm --
echo "백업 완료: $DEST/feedback-$STAMP.jsonl"
