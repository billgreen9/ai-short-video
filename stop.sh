#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8010}"
PID_FILE=".run.pid"
WORKER_PID_FILE=".worker.pid"
WATCH_PID_FILE=".vite-watch.pid"

usage() {
  echo "用法: $0 [-p 端口]  （默认 8010，也可用环境变量 PORT 指定）" >&2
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

# 1. PID 文件停止主进程
if [ -f "$PID_FILE" ]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${PID:-}" ] && kill -0 "$PID" 2>/dev/null; then
    echo "[stop] 停止主服务 (PID $PID)"
    kill "$PID" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$PID" 2>/dev/null || break
      sleep 0.5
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

# 3. 独立 worker 进程
if [ -f "$WORKER_PID_FILE" ]; then
  WORKER="$(cat "$WORKER_PID_FILE" 2>/dev/null || true)"
  if [ -n "${WORKER:-}" ] && kill -0 "$WORKER" 2>/dev/null; then
    echo "[stop] 停止 worker (PID $WORKER)"
    kill "$WORKER" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$WORKER" 2>/dev/null || break
      sleep 0.5
    done
    kill -9 "$WORKER" 2>/dev/null || true
  fi
  rm -f "$WORKER_PID_FILE"
fi

REMAIN="$(pgrep -f "app.workers.node_worker" 2>/dev/null || true)"
if [ -n "$REMAIN" ]; then
  echo "[stop] 清理残留 worker (PID: $REMAIN)"
  kill $REMAIN 2>/dev/null || true
fi

# 4. 前端构建监听
if [ -f "$WATCH_PID_FILE" ]; then
  WATCH="$(cat "$WATCH_PID_FILE" 2>/dev/null || true)"
  if [ -n "${WATCH:-}" ] && kill -0 "$WATCH" 2>/dev/null; then
    echo "[stop] 停止前端构建监听 (PID $WATCH)"
    kill "$WATCH" 2>/dev/null || true
    sleep 0.5
    kill -9 "$WATCH" 2>/dev/null || true
  fi
  rm -f "$WATCH_PID_FILE"
fi

WATCH_REMAIN="$(pgrep -f "vite build --watch" 2>/dev/null || true)"
if [ -n "$WATCH_REMAIN" ]; then
  echo "[stop] 清理残留前端监听 (PID: $WATCH_REMAIN)"
  kill $WATCH_REMAIN 2>/dev/null || true
fi

echo "[stop] 已停止（端口 ${PORT}）"
