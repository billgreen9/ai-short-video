#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PROJECT_NAME="ai-short-video"
PYTHON_BIN="/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"
VENV=".venv"
PORT="${PORT:-8010}"
# 1 = 改代码自动生效：后端 uvicorn --reload + 前端 vite build --watch
HOT="${HOT:-1}"
PID_FILE=".run.pid"
WORKER_PID_FILE=".worker.pid"
WATCH_PID_FILE=".vite-watch.pid"
SERVER_LOG="app.log"
WORKER_LOG="worker.log"
WATCH_LOG="vite-watch.log"

usage() {
  echo "用法: $0 [-p 端口]  （默认 8010）" >&2
  echo "  HOT=1（默认）改代码自动生效；HOT=0 关闭热更新" >&2
  echo "  FORCE_BUILD=1 强制重建前端" >&2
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

# 1. Python 虚拟环境（Python 是解释执行，没有编译步骤）
if [ -d "$VENV" ] && ! grep -q "3.12" "$VENV/pyvenv.cfg" 2>/dev/null; then
  echo "[run] 检测到非 3.12 的旧虚拟环境，删除重建"
  rm -rf "$VENV"
fi
if [ ! -d "$VENV" ]; then
  echo "[run] 创建虚拟环境 $VENV"
  "$PYTHON_BIN" -m venv "$VENV"
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"

echo "[run] 安装后端依赖"
python -m pip install -q -r requirements.txt

# 清理旧字节码，避免残留 pyc 干扰（源码改动由 --reload 重新加载）
find app -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true

# 2. 前端：TS/JSX 必须经过 Vite 构建，源码比产物新才重建
needs_build() {
  [ "${FORCE_BUILD:-0}" = "1" ] && return 0
  [ ! -f "static/editor/index.html" ] && return 0
  local newer
  newer="$(find editor/src editor/index.html editor/vite.config.ts editor/package.json \
    -newer static/editor/index.html -print -quit 2>/dev/null || true)"
  [ -n "$newer" ]
}

# 停掉上一次的构建监听
if [ -f "$WATCH_PID_FILE" ]; then
  OLD_WATCH="$(cat "$WATCH_PID_FILE" 2>/dev/null || true)"
  if [ -n "${OLD_WATCH:-}" ] && kill -0 "$OLD_WATCH" 2>/dev/null; then
    echo "[run] 停止旧的前端监听 (PID $OLD_WATCH)"
    kill "$OLD_WATCH" 2>/dev/null || true
    sleep 0.5
    kill -9 "$OLD_WATCH" 2>/dev/null || true
  fi
  rm -f "$WATCH_PID_FILE"
fi

if command -v npm >/dev/null 2>&1; then
  if [ ! -x "editor/node_modules/.bin/vite" ]; then
    echo "[run] 安装前端依赖"
    ( cd editor && npm install --no-fund --no-audit )
  fi

  if [ "$HOT" = "1" ]; then
    echo "[run] 构建前端并监听 editor/src 变更"
    ( cd editor && npm run build )
    ( cd editor && exec ./node_modules/.bin/vite build --watch --logLevel warn ) >> "$WATCH_LOG" 2>&1 &
    echo "$!" > "$WATCH_PID_FILE"
  elif needs_build; then
    echo "[run] 前端源码有更新，重新构建"
    ( cd editor && npm run build )
  else
    echo "[run] 前端产物已是最新，跳过构建（FORCE_BUILD=1 可强制重建）"
  fi
else
  echo "[run] 未找到 npm，跳过前端构建（/editor 将不可用）" >&2
fi

# 3. 清理旧服务实例
if [ -f "$PID_FILE" ]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${OLD_PID:-}" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    echo "[run] 停止已有服务 (PID $OLD_PID)"
    kill "$OLD_PID" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$OLD_PID" 2>/dev/null || break
      sleep 0.5
    done
    kill -9 "$OLD_PID" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
fi

PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
if [ -n "$PORT_PIDS" ]; then
  echo "[run] 端口 $PORT 被占用 (PID: $PORT_PIDS)，停止后重启"
  kill $PORT_PIDS 2>/dev/null || true
  sleep 1
  PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
  if [ -n "$PORT_PIDS" ]; then
    kill -9 $PORT_PIDS 2>/dev/null || true
    sleep 0.5
    PORT_PIDS="$(lsof -nP -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
    if [ -n "$PORT_PIDS" ]; then
      echo "[run] 端口 $PORT 仍被占用，请执行: lsof -i:$PORT" >&2
      exit 1
    fi
  fi
fi

# 4. 启动 worker（独立进程，主服务重启不打断在跑任务）
if [ -f "$WORKER_PID_FILE" ]; then
  OLD_WORKER="$(cat "$WORKER_PID_FILE" 2>/dev/null || true)"
  if [ -n "${OLD_WORKER:-}" ] && kill -0 "$OLD_WORKER" 2>/dev/null; then
    echo "[run] 停止旧 worker (PID $OLD_WORKER)"
    kill "$OLD_WORKER" 2>/dev/null || true
    for _ in $(seq 1 10); do
      kill -0 "$OLD_WORKER" 2>/dev/null || break
      sleep 0.3
    done
    kill -9 "$OLD_WORKER" 2>/dev/null || true
  fi
  rm -f "$WORKER_PID_FILE"
fi

echo "[run] 启动执行 worker"
nohup python -m app.workers.node_worker >> "$WORKER_LOG" 2>&1 &
echo "$!" > "$WORKER_PID_FILE"

# 5. 启动服务
# --timeout-graceful-shutdown：SSE 是长连接，不设上限会让 --reload 卡在等待连接关闭
UVICORN_ARGS=(--host 0.0.0.0 --port "$PORT" --timeout-graceful-shutdown 3)
if [ "$HOT" = "1" ]; then
  UVICORN_ARGS+=(--reload --reload-dir app --reload-dir pipeline)
fi

echo "============================================"
echo "  $PROJECT_NAME 启动中（画布后端 + v5 管线 单端口合并）"
echo "  站点首页: http://localhost:$PORT/"
echo "  故事工作台: http://localhost:$PORT/studio/"
echo "  画布编辑器: http://localhost:$PORT/editor/"
echo "  监听端口: $PORT"
echo "  热更新: $([ "$HOT" = "1" ] && echo '开（后端自动重载 / 前端自动重建）' || echo '关')"
echo "  前端开发: cd editor && ./start.sh  (8011, HMR)"
echo "============================================"

env PORT="$PORT" python -m uvicorn merged_main:app "${UVICORN_ARGS[@]}" >> "$SERVER_LOG" 2>&1 &
APP_PID=$!
echo "$APP_PID" > "$PID_FILE"

cleanup() {
  kill "$APP_PID" 2>/dev/null || true
  if [ -f "$WATCH_PID_FILE" ]; then
    WATCH="$(cat "$WATCH_PID_FILE" 2>/dev/null || true)"
    [ -n "${WATCH:-}" ] && kill "$WATCH" 2>/dev/null || true
    rm -f "$WATCH_PID_FILE"
  fi
  rm -f "$PID_FILE"
}
trap cleanup INT TERM EXIT

echo "[run] 日志: $SERVER_LOG / $WORKER_LOG / $WATCH_LOG"
wait "$APP_PID"
