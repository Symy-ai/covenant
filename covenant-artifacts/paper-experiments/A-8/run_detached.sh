#!/bin/bash
# A-8 脱离会话运行器。由 `systemd-run --user` 瞬态单元调用：进程进入自己的 cgroup，
# 不再随 Hermes 会话 / execute_code 内核的 cgroup 清理被 SIGTERM（前两次运行分别死于会话中断 EXIT=143
# 与 stage1 结束后的静默 SIGTERM）。setsid/nohup 只换会话不换 cgroup，不够。
# 用法：run_detached.sh <日志文件名> <A8_STAGES 值；空串 = 全部阶段 + 落盘>
cd /home/spark/briefs/paper-experiments/A-8 || exit 127
LOG="$1"; export A8_STAGES="$2"
unset A8_OUT A8_B A8_TRIALS A8_FRESH A8_NO_MUTATION
echo "START $(date '+%F %T %Z') A8_STAGES=${A8_STAGES:-all} pid=$$ unit=${INVOCATION_ID:-?}" >> "$LOG"
/home/spark/venv/bin/python script.py >> "$LOG" 2>&1
rc=$?
echo "EXIT=$rc $(date '+%F %T %Z')" >> "$LOG"
exit $rc
