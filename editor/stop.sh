#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8011}"
PID_FILE=".dev.pid"

usage() {
  echo "用法: $0 [-p 端口]  （默认 8011，也可用环境变量 PORT 指定）" >&2
  exit 1
}

while getopts ":p:h" opt; do
  case "$opt" in
    p) PORT="$OPTARG" ;;
    h) usage ;;
    \?) echo "未知参数: -$OPTARG" >&2; usage ;;
    :) echo "参数 -$OPTARG 需要一个值" >&2; usage ;;
  esac
done
shift $((OPTIND - 1))

case "$PORT" in
  ''|*[!0-9]*) echo "端口必须为数字: $PORT" >&2; usage ;;
esac

# 1. PID 文件停止
if [ -f "$PID_FILE" ]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${PID:-}" ] && kill -0 "$PID" 2>/dev/null; then
    echo "[stop] 停止前端 dev 服务 (PID $PID)"
    kill "$PID" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$PID" 2>/dev/null || break
      sleep 0.3
    done
    kill -9 "$PID" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
fi

# 2. 按端口兜底
PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
if [ -n "$PORT_PIDS" ]; then
  echo "[stop] 清理端口 $PORT 占用进程 (PID: $PORT_PIDS)"
  kill $PORT_PIDS 2>/dev/null || true
  sleep 1
  PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
  if [ -n "$PORT_PIDS" ]; then
    kill -9 $PORT_PIDS 2>/dev/null || true
  fi
fi

echo "[stop] 已停止（端口 ${PORT}）"
