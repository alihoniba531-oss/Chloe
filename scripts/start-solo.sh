#!/usr/bin/env bash
# 个人自用一键全开启动脚本：从任意当前目录调用，绝不读取或打印 .env* 内容。
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
REPO_ROOT=$(cd "$SCRIPT_DIR/.." && pwd -P)

DEV_MODE="${DEV_MODE:-1}"
CHLOE_SOLO_USER="${CHLOE_SOLO_USER:-tester}"
CHLOE_BACKEND_PORT="${CHLOE_BACKEND_PORT:-8010}"
CHLOE_FRONTEND_PORT="${CHLOE_FRONTEND_PORT:-3000}"
CHLOE_DB_PATH="${CHLOE_DB_PATH:-$REPO_ROOT/backend/local-avatar.db}"
CHLOE_UPLOADS_DIR="${CHLOE_UPLOADS_DIR:-$REPO_ROOT/backend/uploads/local-avatar}"
CHLOE_CLAUDE_AGENT="${CHLOE_CLAUDE_AGENT:-1}"
# CHLOE_CLAUDE_UNIFIED_TOOLS 默认开启（!= "0"），设为 0 可一键回滚到旧工具集与旧路径。
CHLOE_CHAT_IMAGE_TOOL="${CHLOE_CHAT_IMAGE_TOOL:-1}"
CHLOE_LOCAL_WATCH="${CHLOE_LOCAL_WATCH:-1}"
CHLOE_NOVEL="${CHLOE_NOVEL:-1}"
CHLOE_NOVEL_USERS="${CHLOE_NOVEL_USERS:-$CHLOE_SOLO_USER}"
CHLOE_NOVEL_CHAT="${CHLOE_NOVEL_CHAT:-1}"
CHLOE_NOVEL_CHAT_CREATE="${CHLOE_NOVEL_CHAT_CREATE:-1}"
CHLOE_NOVEL_CHAT_FEEDBACK="${CHLOE_NOVEL_CHAT_FEEDBACK:-1}"
CHLOE_STUDIO="${CHLOE_STUDIO:-1}"
CHLOE_STUDIO_OWNERS="${CHLOE_STUDIO_OWNERS:-$CHLOE_SOLO_USER}"
CHLOE_STUDIO_REQUIRE_JWT="${CHLOE_STUDIO_REQUIRE_JWT:-0}"
CHLOE_DISCUSS="${CHLOE_DISCUSS:-1}"
CHLOE_DISCUSS_USERS="${CHLOE_DISCUSS_USERS:-$CHLOE_SOLO_USER}"
CHLOE_DISCUSS_CHAT="${CHLOE_DISCUSS_CHAT:-1}"
CHLOE_DISCUSS_CHAT_CARDS="${CHLOE_DISCUSS_CHAT_CARDS:-1}"
CHLOE_SONG_AGENT="${CHLOE_SONG_AGENT:-1}"
CHLOE_SONG_USERS="${CHLOE_SONG_USERS:-$CHLOE_SOLO_USER}"
CHLOE_EXTERNAL_TOOLS="${CHLOE_EXTERNAL_TOOLS:-0}"
CHLOE_BACKEND_ORIGIN="${CHLOE_BACKEND_ORIGIN:-http://127.0.0.1:${CHLOE_BACKEND_PORT}}"

export DEV_MODE CHLOE_SOLO_USER CHLOE_BACKEND_PORT CHLOE_FRONTEND_PORT \
    CHLOE_DB_PATH CHLOE_UPLOADS_DIR CHLOE_CLAUDE_AGENT CHLOE_CHAT_IMAGE_TOOL \
    CHLOE_LOCAL_WATCH CHLOE_NOVEL CHLOE_NOVEL_USERS CHLOE_NOVEL_CHAT \
    CHLOE_NOVEL_CHAT_CREATE CHLOE_NOVEL_CHAT_FEEDBACK CHLOE_STUDIO \
    CHLOE_STUDIO_OWNERS CHLOE_STUDIO_REQUIRE_JWT CHLOE_DISCUSS \
    CHLOE_DISCUSS_USERS CHLOE_DISCUSS_CHAT CHLOE_DISCUSS_CHAT_CARDS \
    CHLOE_SONG_AGENT CHLOE_SONG_USERS CHLOE_EXTERNAL_TOOLS \
    CHLOE_BACKEND_ORIGIN

if [ -n "${CHLOE_EXT_MCP_SECRET:-}" ]; then
    export CHLOE_EXT_MCP_SECRET
else
    unset CHLOE_EXT_MCP_SECRET
fi

if [ -x "$REPO_ROOT/backend/.venv/bin/python" ]; then
    PYTHON_BIN="$REPO_ROOT/backend/.venv/bin/python"
else
    PYTHON_BIN="python3"
fi

BACKEND_CMD=("$PYTHON_BIN" -m uvicorn main:app --host 127.0.0.1 --port "$CHLOE_BACKEND_PORT")
if [ -f "$REPO_ROOT/backend/.env.local" ]; then
    BACKEND_CMD+=(--env-file .env.local)
fi
FRONTEND_CMD=(npm run dev -- -p "$CHLOE_FRONTEND_PORT")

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
    printf 'CHLOE_SOLO_USER=%s\n' "$CHLOE_SOLO_USER"
    printf 'CHLOE_BACKEND_PORT=%s\n' "$CHLOE_BACKEND_PORT"
    printf 'CHLOE_FRONTEND_PORT=%s\n' "$CHLOE_FRONTEND_PORT"
    printf 'CHLOE_BACKEND_ORIGIN=%s\n' "$CHLOE_BACKEND_ORIGIN"
    printf 'CHLOE_DB_PATH=%s\n' "$CHLOE_DB_PATH"
    printf 'CHLOE_UPLOADS_DIR=%s\n' "$CHLOE_UPLOADS_DIR"
    printf 'CHLOE_CLAUDE_AGENT=%s\n' "$CHLOE_CLAUDE_AGENT"
    printf 'CHLOE_CHAT_IMAGE_TOOL=%s\n' "$CHLOE_CHAT_IMAGE_TOOL"
    printf 'CHLOE_LOCAL_WATCH=%s\n' "$CHLOE_LOCAL_WATCH"
    printf 'CHLOE_NOVEL=%s\n' "$CHLOE_NOVEL"
    printf 'CHLOE_NOVEL_USERS=%s\n' "$CHLOE_NOVEL_USERS"
    printf 'CHLOE_NOVEL_CHAT=%s\n' "$CHLOE_NOVEL_CHAT"
    printf 'CHLOE_NOVEL_CHAT_CREATE=%s\n' "$CHLOE_NOVEL_CHAT_CREATE"
    printf 'CHLOE_NOVEL_CHAT_FEEDBACK=%s\n' "$CHLOE_NOVEL_CHAT_FEEDBACK"
    printf 'CHLOE_STUDIO=%s\n' "$CHLOE_STUDIO"
    printf 'CHLOE_STUDIO_OWNERS=%s\n' "$CHLOE_STUDIO_OWNERS"
    printf 'CHLOE_STUDIO_REQUIRE_JWT=%s\n' "$CHLOE_STUDIO_REQUIRE_JWT"
    printf 'CHLOE_DISCUSS=%s\n' "$CHLOE_DISCUSS"
    printf 'CHLOE_DISCUSS_USERS=%s\n' "$CHLOE_DISCUSS_USERS"
    printf 'CHLOE_DISCUSS_CHAT=%s\n' "$CHLOE_DISCUSS_CHAT"
    printf 'CHLOE_DISCUSS_CHAT_CARDS=%s\n' "$CHLOE_DISCUSS_CHAT_CARDS"
    printf 'CHLOE_SONG_AGENT=%s\n' "$CHLOE_SONG_AGENT"
    printf 'CHLOE_SONG_USERS=%s\n' "$CHLOE_SONG_USERS"
    printf 'CHLOE_EXTERNAL_TOOLS=%s\n' "$CHLOE_EXTERNAL_TOOLS"
    if [ -n "${CHLOE_EXT_MCP_SECRET:-}" ]; then
        printf 'CHLOE_EXT_MCP_SECRET: <set>\n'
    else
        printf 'CHLOE_EXT_MCP_SECRET: <unset>\n'
    fi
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

mkdir -p "$(dirname "$CHLOE_DB_PATH")" "$CHLOE_UPLOADS_DIR"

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

printf '启动后端：http://127.0.0.1:%s\n' "$CHLOE_BACKEND_PORT"
(cd "$REPO_ROOT/backend" && exec "${BACKEND_CMD[@]}") &
BACKEND_PID=$!
printf '启动前端：http://127.0.0.1:%s\n' "$CHLOE_FRONTEND_PORT"
(cd "$REPO_ROOT/frontend" && exec "${FRONTEND_CMD[@]}") &
FRONTEND_PID=$!

while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
    sleep 1
done
