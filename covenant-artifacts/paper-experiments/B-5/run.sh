#!/usr/bin/env bash
# B-5 运行入口：由 systemd-run --user 调用，脱离会话 cgroup。用法：run.sh <phase> [logname]
set -u
cd /home/spark/briefs/paper-experiments/B-5 || exit 1
PHASE="${1:?phase}"
LOG="${2:-run_${PHASE}.log}"
PY=/home/spark/venv/bin/python
echo "[$(date '+%F %T')] START phase=${PHASE} py=$PY" >> "$LOG"
"$PY" driver.py --run "$PHASE" >> "$LOG" 2>&1
RC=$?
echo "[$(date '+%F %T')] END phase=${PHASE} rc=${RC}" >> "$LOG"
exit $RC
