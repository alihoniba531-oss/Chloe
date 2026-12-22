#!/usr/bin/env bash
# 个人自用一键全开启动脚本：从任意当前目录调用，绝不读取或打印 .env* 内容。
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
REPO_ROOT=$(cd "$SCRIPT_DIR/.." && pwd -P)

DEV_MODE="${DEV_MODE:-1}"
FIONA_SOLO_USER="${FIONA_SOLO_USER:-tester}"
FIONA_BACKEND_PORT="${FIONA_BACKEND_PORT:-8010}"
FIONA_FRONTEND_PORT="${FIONA_FRONTEND_PORT:-3000}"
FIONA_DB_PATH="${FIONA_DB_PATH:-$REPO_ROOT/backend/local-avatar.db}"
FIONA_UPLOADS_DIR="${FIONA_UPLOADS_DIR:-$REPO_ROOT/backend/uploads/local-avatar}"
FIONA_CLAUDE_AGENT="${FIONA_CLAUDE_AGENT:-1}"
FIONA_CHAT_IMAGE_TOOL="${FIONA_CHAT_IMAGE_TOOL:-1}"
FIONA_LOCAL_WATCH="${FIONA_LOCAL_WATCH:-1}"
FIONA_NOVEL="${FIONA_NOVEL:-1}"
FIONA_NOVEL_USERS="${FIONA_NOVEL_USERS:-$FIONA_SOLO_USER}"
FIONA_NOVEL_CHAT="${FIONA_NOVEL_CHAT:-1}"
FIONA_NOVEL_CHAT_CREATE="${FIONA_NOVEL_CHAT_CREATE:-1}"
FIONA_NOVEL_CHAT_FEEDBACK="${FIONA_NOVEL_CHAT_FEEDBACK:-1}"
FIONA_STUDIO="${FIONA_STUDIO:-1}"
FIONA_STUDIO_OWNERS="${FIONA_STUDIO_OWNERS:-$FIONA_SOLO_USER}"
FIONA_STUDIO_REQUIRE_JWT="${FIONA_STUDIO_REQUIRE_JWT:-0}"
FIONA_DISCUSS="${FIONA_DISCUSS:-1}"
FIONA_DISCUSS_USERS="${FIONA_DISCUSS_USERS:-$FIONA_SOLO_USER}"
FIONA_DISCUSS_CHAT="${FIONA_DISCUSS_CHAT:-1}"
FIONA_DISCUSS_CHAT_CARDS="${FIONA_DISCUSS_CHAT_CARDS:-1}"
FIONA_SONG_AGENT="${FIONA_SONG_AGENT:-1}"
FIONA_SONG_USERS="${FIONA_SONG_USERS:-$FIONA_SOLO_USER}"
FIONA_BACKEND_ORIGIN="${FIONA_BACKEND_ORIGIN:-http://127.0.0.1:${FIONA_BACKEND_PORT}}"

export DEV_MODE FIONA_SOLO_USER FIONA_BACKEND_PORT FIONA_FRONTEND_PORT \
    FIONA_DB_PATH FIONA_UPLOADS_DIR FIONA_CLAUDE_AGENT FIONA_CHAT_IMAGE_TOOL \
    FIONA_LOCAL_WATCH FIONA_NOVEL FIONA_NOVEL_USERS FIONA_NOVEL_CHAT \
    FIONA_NOVEL_CHAT_CREATE FIONA_NOVEL_CHAT_FEEDBACK FIONA_STUDIO \
    FIONA_STUDIO_OWNERS FIONA_STUDIO_REQUIRE_JWT FIONA_DISCUSS \
    FIONA_DISCUSS_USERS FIONA_DISCUSS_CHAT FIONA_DISCUSS_CHAT_CARDS \
    FIONA_SONG_AGENT FIONA_SONG_USERS FIONA_BACKEND_ORIGIN

if [ -x "$REPO_ROOT/backend/.venv/bin/python" ]; then
    PYTHON_BIN="$REPO_ROOT/backend/.venv/bin/python"
else
    PYTHON_BIN="python3"
fi

BACKEND_CMD=("$PYTHON_BIN" -m uvicorn main:app --host 127.0.0.1 --port "$FIONA_BACKEND_PORT")
if [ -f "$REPO_ROOT/backend/.env.local" ]; then
    BACKEND_CMD+=(--env-file .env.local)
fi
FRONTEND_CMD=(npm run dev -- -p "$FIONA_FRONTEND_PORT")

DRY_RUN=0
PRINT_ENV=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        --print-env) PRINT_ENV=1 ;;
        *)
            echo "未知参数：$arg（支持 --dry-run、--print-env）" >&2
            exit 2
            ;;
    esac
done

print_plan() {
    printf '仓库根：%s\n' "$REPO_ROOT"
    printf 'PYTHON_BIN=%s\n' "$PYTHON_BIN"
    printf 'DEV_MODE=%s\n' "$DEV_MODE"
    printf 'FIONA_SOLO_USER=%s\n' "$FIONA_SOLO_USER"
    printf 'FIONA_BACKEND_PORT=%s\n' "$FIONA_BACKEND_PORT"
    printf 'FIONA_FRONTEND_PORT=%s\n' "$FIONA_FRONTEND_PORT"
    printf 'FIONA_BACKEND_ORIGIN=%s\n' "$FIONA_BACKEND_ORIGIN"
    printf 'FIONA_DB_PATH=%s\n' "$FIONA_DB_PATH"
    printf 'FIONA_UPLOADS_DIR=%s\n' "$FIONA_UPLOADS_DIR"
    printf 'FIONA_CLAUDE_AGENT=%s\n' "$FIONA_CLAUDE_AGENT"
    printf 'FIONA_CHAT_IMAGE_TOOL=%s\n' "$FIONA_CHAT_IMAGE_TOOL"
    printf 'FIONA_LOCAL_WATCH=%s\n' "$FIONA_LOCAL_WATCH"
    printf 'FIONA_NOVEL=%s\n' "$FIONA_NOVEL"
    printf 'FIONA_NOVEL_USERS=%s\n' "$FIONA_NOVEL_USERS"
    printf 'FIONA_NOVEL_CHAT=%s\n' "$FIONA_NOVEL_CHAT"
    printf 'FIONA_NOVEL_CHAT_CREATE=%s\n' "$FIONA_NOVEL_CHAT_CREATE"
    printf 'FIONA_NOVEL_CHAT_FEEDBACK=%s\n' "$FIONA_NOVEL_CHAT_FEEDBACK"
    printf 'FIONA_STUDIO=%s\n' "$FIONA_STUDIO"
    printf 'FIONA_STUDIO_OWNERS=%s\n' "$FIONA_STUDIO_OWNERS"
    printf 'FIONA_STUDIO_REQUIRE_JWT=%s\n' "$FIONA_STUDIO_REQUIRE_JWT"
    printf 'FIONA_DISCUSS=%s\n' "$FIONA_DISCUSS"
    printf 'FIONA_DISCUSS_USERS=%s\n' "$FIONA_DISCUSS_USERS"
    printf 'FIONA_DISCUSS_CHAT=%s\n' "$FIONA_DISCUSS_CHAT"
    printf 'FIONA_DISCUSS_CHAT_CARDS=%s\n' "$FIONA_DISCUSS_CHAT_CARDS"
    printf 'FIONA_SONG_AGENT=%s\n' "$FIONA_SONG_AGENT"
    printf 'FIONA_SONG_USERS=%s\n' "$FIONA_SONG_USERS"
    printf '后端命令（工作目录 %s）：' "$REPO_ROOT/backend"
    printf '%q ' "${BACKEND_CMD[@]}"
    printf '\n'
    printf '前端命令（工作目录 %s）：' "$REPO_ROOT/frontend"
    printf '%q ' "${FRONTEND_CMD[@]}"
    printf '\n'
}

if [ "$DRY_RUN" -eq 1 ] || [ "$PRINT_ENV" -eq 1 ]; then
    print_plan
    exit 0
fi

mkdir -p "$(dirname "$FIONA_DB_PATH")" "$FIONA_UPLOADS_DIR"

BACKEND_PID=""
FRONTEND_PID=""
cleanup() {
    trap - EXIT INT TERM
    if [ -n "$FRONTEND_PID" ] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
        kill "$FRONTEND_PID" 2>/dev/null || true
    fi
    if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
        kill "$BACKEND_PID" 2>/dev/null || true
    fi
    if [ -n "$FRONTEND_PID" ]; then
        wait "$FRONTEND_PID" 2>/dev/null || true
    fi
    if [ -n "$BACKEND_PID" ]; then
        wait "$BACKEND_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT INT TERM

printf '启动后端：http://127.0.0.1:%s\n' "$FIONA_BACKEND_PORT"
(cd "$REPO_ROOT/backend" && exec "${BACKEND_CMD[@]}") &
BACKEND_PID=$!
printf '启动前端：http://127.0.0.1:%s\n' "$FIONA_FRONTEND_PORT"
(cd "$REPO_ROOT/frontend" && exec "${FRONTEND_CMD[@]}") &
FRONTEND_PID=$!

while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
    sleep 1
done
