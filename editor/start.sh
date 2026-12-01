#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PROJECT_NAME="ai-short-video-editor"
PORT="${PORT:-8011}"
PID_FILE=".dev.pid"
VITE_BIN="node_modules/.bin/vite"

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

if ! command -v npm >/dev/null 2>&1; then
  echo "未找到 npm，请先安装 Node.js" >&2
  exit 1
fi

# 1. 依赖（node_modules 缺失时才安装）
if [ ! -x "$VITE_BIN" ]; then
  echo "[dev] 安装前端依赖"
  npm install --no-fund --no-audit
fi

# 2. 清理旧实例
if [ -f "$PID_FILE" ]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${OLD_PID:-}" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    echo "[dev] 停止已有实例 (PID $OLD_PID)"
    kill "$OLD_PID" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$OLD_PID" 2>/dev/null || break
      sleep 0.3
    done
    kill -9 "$OLD_PID" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
fi

PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
if [ -n "$PORT_PIDS" ]; then
  echo "[dev] 端口 $PORT 被占用 (PID: $PORT_PIDS)，停止后重启"
  kill $PORT_PIDS 2>/dev/null || true
  sleep 1
  PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
  if [ -n "$PORT_PIDS" ]; then
    kill -9 $PORT_PIDS 2>/dev/null || true
    sleep 0.5
    PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
    if [ -n "$PORT_PIDS" ]; then
      echo "[dev] 端口 $PORT 仍被占用，请执行: lsof -i:$PORT" >&2
      exit 1
    fi
  fi
fi

# 3. 启动（/api 由 vite.config.ts 代理到后端 8010）
echo "============================================"
echo "  $PROJECT_NAME 启动中"
echo "  访问地址: http://127.0.0.1:$PORT/editor/"
echo "  监听端口: $PORT"
echo "  接口代理: /api -> http://127.0.0.1:8010"
echo "============================================"

"$VITE_BIN" --port "$PORT" --strictPort --host 127.0.0.1 &
VITE_PID=$!
echo "$VITE_PID" > "$PID_FILE"
trap 'kill "$VITE_PID" 2>/dev/null || true; rm -f "$PID_FILE"' INT TERM EXIT
wait "$VITE_PID"
