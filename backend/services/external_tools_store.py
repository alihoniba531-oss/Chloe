"""SQLite store and independent AES-256-GCM credential vault for external MCP tools."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import uuid

import aiosqlite
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import database
from services import ext_tool_security
from services.external_mcp_client import normalize_mcp_endpoint_url, validate_auth_header_name
from utils import db_txn

_KEY_ID_DOMAIN = b"chloe:ext-mcp:key-id:v1"
_ACTION_CARD_TTL_MINUTES = 15
_SLUG_RE = re.compile(r"[^a-z0-9-]+")

EXTERNAL_TOOLS_TABLES_DDL = (
    """CREATE TABLE IF NOT EXISTS external_mcp_servers (
        id                   TEXT PRIMARY KEY,
        username             TEXT NOT NULL,
        display_name         TEXT NOT NULL CHECK(length(display_name) BETWEEN 1 AND 64),
        slug                 TEXT NOT NULL CHECK(length(slug) BETWEEN 1 AND 32),
        endpoint_url         TEXT NOT NULL CHECK(length(endpoint_url) <= 512),
        auth_type            TEXT NOT NULL CHECK(auth_type IN ('none', 'bearer', 'api_key_header')),
        auth_header_name     TEXT DEFAULT NULL,
        cred_ciphertext      BLOB DEFAULT NULL,
        cred_key_id          TEXT DEFAULT NULL,
        cred_last4           TEXT NOT NULL DEFAULT '',
        enabled              INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
        status               TEXT NOT NULL DEFAULT 'pending'
                             CHECK(status IN ('pending', 'active', 'degraded', 'circuit_open', 'needs_reentry', 'disabled')),
        protocol_version     TEXT DEFAULT NULL,
        server_info_clean    TEXT NOT NULL DEFAULT '',
        consecutive_failures INTEGER NOT NULL DEFAULT 0,
        circuit_open_until   TEXT DEFAULT NULL,
        cooldown_ms          INTEGER NOT NULL DEFAULT 0,
        last_sync_at         TEXT DEFAULT NULL,
        last_error_code      TEXT DEFAULT NULL,
        created_at           TEXT NOT NULL,
        updated_at           TEXT NOT NULL,
        UNIQUE(username, endpoint_url)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_ext_mcp_servers_user ON external_mcp_servers(username)",
    """CREATE TABLE IF NOT EXISTS external_mcp_tools (
        id                      TEXT PRIMARY KEY,
        server_id               TEXT NOT NULL,
        username                TEXT NOT NULL,
        raw_name                TEXT NOT NULL CHECK(length(raw_name) BETWEEN 1 AND 128),
        namespaced_name         TEXT NOT NULL CHECK(length(namespaced_name) BETWEEN 1 AND 64),
        sanitized_title         TEXT NOT NULL DEFAULT '',
        sanitized_description   TEXT NOT NULL DEFAULT '',
        input_schema_json       TEXT NOT NULL DEFAULT '{}',
        annotations_json        TEXT NOT NULL DEFAULT '{}',
        fingerprint             TEXT NOT NULL,
        approved_fingerprint    TEXT DEFAULT NULL,
        risk_level              TEXT NOT NULL DEFAULT 'confirm_write'
                                CHECK(risk_level IN ('read_only', 'confirm_write', 'confirm_destructive', 'forbidden')),
        risk_reasons_json       TEXT NOT NULL DEFAULT '[]',
        poison_findings_json    TEXT NOT NULL DEFAULT '[]',
        status                  TEXT NOT NULL DEFAULT 'disabled'
                                CHECK(status IN ('active', 'quarantined_rug_pull', 'quarantined_poison', 'disabled', 'removed')),
        last_seen_at            TEXT NOT NULL,
        created_at              TEXT NOT NULL,
        updated_at              TEXT NOT NULL,
        UNIQUE(username, server_id, raw_name),
        UNIQUE(username, namespaced_name)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_ext_mcp_tools_user_status ON external_mcp_tools(username, status, risk_level)",
    "CREATE INDEX IF NOT EXISTS idx_ext_mcp_tools_server ON external_mcp_tools(username, server_id)",
    """CREATE TABLE IF NOT EXISTS external_action_cards (
        id                      TEXT PRIMARY KEY,
        owner_username          TEXT NOT NULL,
        conversation_id         TEXT NOT NULL,
        server_id               TEXT NOT NULL,
        tool_id                 TEXT NOT NULL,
        namespaced_name         TEXT NOT NULL,
        risk_level              TEXT NOT NULL CHECK(risk_level IN ('confirm_write', 'confirm_destructive')),
        tool_fingerprint        TEXT NOT NULL,
        args_json               TEXT NOT NULL,
        args_sha256             TEXT NOT NULL,
        request_nonce           TEXT NOT NULL,
        summary_json            TEXT NOT NULL,
        status                  TEXT NOT NULL DEFAULT 'pending'
                                CHECK(status IN ('pending', 'executing', 'executed', 'cancelled', 'expired', 'invalidated', 'failed')),
        result_text             TEXT NOT NULL DEFAULT '',
        expires_at              TEXT NOT NULL,
        created_at              TEXT NOT NULL,
        updated_at              TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_ext_action_cards_owner ON external_action_cards(owner_username, status)",
    "CREATE INDEX IF NOT EXISTS idx_ext_mcp_tools_user_server_status ON external_mcp_tools(username, server_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_ext_action_cards_owner_server_status ON external_action_cards(owner_username, server_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_ext_action_cards_owner_tool_status ON external_action_cards(owner_username, tool_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_ext_action_cards_owner_status_expires ON external_action_cards(owner_username, status, expires_at)",
)

_ENSURED_DB_LOCK = threading.Lock()
_ENSURED_DB_KEYS: set[tuple[str, int, int]] = set()
_BOLD_TAG_RE = re.compile(r"</?(?:b|strong)\b[^>]*>", re.IGNORECASE)


class ExtMcpUnavailableError(RuntimeError):
    """Encryption key missing or invalid; fail-closed without plaintext fallback."""


class ExtMcpNeedsReentryError(RuntimeError):
    """Stored credential cannot be decrypted with current or previous key."""


class ExternalSecretText(str):
    """Redacted repr wrapper preventing credential leakage in logs/tracebacks."""

    def __repr__(self) -> str:
        return "<ExternalSecretText redacted>"

    __str__ = str.__str__


def external_tools_enabled() -> bool:
    return os.getenv("CHLOE_EXTERNAL_TOOLS", "0") == "1"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _decode_secret(raw: str) -> bytes:
    try:
        secret = base64.b64decode(raw.encode("ascii"), altchars=b"-_", validate=True)
        if len(secret) != 32 or base64.urlsafe_b64encode(secret).decode("ascii") != raw:
            raise ValueError
        return secret
    except (ValueError, UnicodeError):
        raise ExtMcpUnavailableError("外部工具密钥未正确配置") from None


def _current_secret() -> bytes:
    return _decode_secret(os.getenv("CHLOE_EXT_MCP_SECRET", ""))


def _key_id(secret: bytes) -> str:
    return hmac.new(secret, _KEY_ID_DOMAIN, hashlib.sha256).hexdigest()[:16]


def _aad(username: str, endpoint_url: str, auth_type: str, auth_header_name: str | None) -> bytes:
    return json.dumps(
        ["chloe:ext-mcp:v1", username, endpoint_url, auth_type, auth_header_name or ""],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")


def encrypt_credential(
    credential: str,
    username: str,
    endpoint_url: str,
    auth_type: str,
    auth_header_name: str | None = None,
) -> tuple[bytes, str, str]:
    secret = _current_secret()
    nonce = secrets.token_bytes(12)
    ct = AESGCM(secret).encrypt(nonce, credential.encode("utf-8"), _aad(username, endpoint_url, auth_type, auth_header_name))
    last4 = credential[-4:] if len(credential) >= 8 else ""
    return b"\x01" + nonce + ct, _key_id(secret), last4


def decrypt_credential(
    ciphertext: bytes | None,
    stored_key_id: str | None,
    username: str,
    endpoint_url: str,
    auth_type: str,
    auth_header_name: str | None = None,
) -> ExternalSecretText | None:
    if auth_type == "none":
        return None
    current = _current_secret()
    if not isinstance(stored_key_id, str) or not re.fullmatch(r"[0-9a-f]{16}", stored_key_id):
        raise ExtMcpNeedsReentryError("请重新填写访问密钥")
    keys = [current]
    for raw in os.getenv("CHLOE_EXT_MCP_SECRET_PREVIOUS", "").split(","):
        val = raw.strip()
        if not val:
            continue
        try:
            keys.append(_decode_secret(val))
        except ExtMcpUnavailableError:
            pass
    selected = next((k for k in keys if hmac.compare_digest(_key_id(k), stored_key_id)), None)
    if selected is None or not isinstance(ciphertext, (bytes, bytearray)) or len(ciphertext) < 30 or ciphertext[0] != 1:
        raise ExtMcpNeedsReentryError("请重新填写访问密钥")
    try:
        plain = AESGCM(selected).decrypt(
            bytes(ciphertext[1:13]),
            bytes(ciphertext[13:]),
            _aad(username, endpoint_url, auth_type, auth_header_name),
        ).decode("utf-8")
    except Exception:
        raise ExtMcpNeedsReentryError("请重新填写访问密钥") from None
    return ExternalSecretText(plain)


def canonical_args_sha256(args: dict) -> str:
    raw = json.dumps(args if isinstance(args, dict) else {}, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _make_slug(display_name: str, server_id: str = "") -> str:
    base = _SLUG_RE.sub("-", (display_name or "").strip().lower()).strip("-")
    if not base:
        base = "mcp"
    suffix = (server_id or hashlib.sha256((display_name or "x").encode("utf-8")).hexdigest())[:6].lower()
    base = base[:17].rstrip("-") or "mcp"
    return f"{base}-{suffix}"[:24].rstrip("-")


async def _db_cache_key(db) -> tuple[str, int, int] | None:
    try:
        async with db.execute("PRAGMA database_list") as cur:
            rows = await cur.fetchall()
    except Exception:
        return None
    main_path: str | None = None
    for row in rows or ():
        name = None
        file_path = None
        try:
            if isinstance(row, (tuple, list)):
                if len(row) >= 3:
                    name, file_path = row[1], row[2]
            else:
                try:
                    name = row["name"]
                    file_path = row["file"]
                except (TypeError, KeyError, IndexError):
                    if len(row) >= 3:
                        name, file_path = row[1], row[2]
        except Exception:
            continue
        if name == "main":
            main_path = file_path if isinstance(file_path, str) else None
            break
    if not main_path or not main_path.strip() or main_path == ":memory:":
        return None
    try:
        resolved = os.path.realpath(main_path)
        st = os.stat(resolved)
    except OSError:
        return None
    return (resolved, st.st_dev, st.st_ino)


def _invalidate_db_cache_key(key: tuple[str, int, int] | None) -> None:
    if key is None:
        return
    with _ENSURED_DB_LOCK:
        _ENSURED_DB_KEYS.discard(key)


def _is_missing_table_error(exc: sqlite3.OperationalError) -> bool:
    return "no such table" in str(exc).lower()


async def ensure_external_tools_tables(db, *, force: bool = False) -> None:
    key = await _db_cache_key(db)
    if key is not None:
        if force:
            _invalidate_db_cache_key(key)
        else:
            with _ENSURED_DB_LOCK:
                if key in _ENSURED_DB_KEYS:
                    return
    for ddl in EXTERNAL_TOOLS_TABLES_DDL:
        await db.execute(ddl)
    if key is None:
        key = await _db_cache_key(db)
    if key is not None:
        with _ENSURED_DB_LOCK:
            _ENSURED_DB_KEYS.add(key)


async def _run_with_external_tables(db, op):
    was_in_txn = bool(getattr(db, "in_transaction", False))
    await ensure_external_tools_tables(db)
    try:
        return await op()
    except sqlite3.OperationalError as exc:
        if not _is_missing_table_error(exc):
            raise
        if not was_in_txn and bool(getattr(db, "in_transaction", False)):
            try:
                await db.rollback()
            except Exception:
                pass
        _invalidate_db_cache_key(await _db_cache_key(db))
        await ensure_external_tools_tables(db, force=True)
        return await op()


async def delete_user_external_tools_data(db, username: str) -> None:
    async def _op() -> None:
        await db.execute("DELETE FROM external_action_cards WHERE owner_username = ?", (username,))
        await db.execute("DELETE FROM external_mcp_tools WHERE username = ?", (username,))
        await db.execute("DELETE FROM external_mcp_servers WHERE username = ?", (username,))

    await _run_with_external_tables(db, _op)


def _public_server_row(row) -> dict:
    return {
        "id": row["id"],
        "display_name": row["display_name"],
        "slug": row["slug"],
        "endpoint_url": row["endpoint_url"],
        "auth_type": row["auth_type"],
        "auth_header_name": row["auth_header_name"],
        "has_credential": bool(row["cred_ciphertext"]),
        "cred_last4": row["cred_last4"] or "",
        "enabled": bool(row["enabled"]),
        "status": row["status"],
        "protocol_version": row["protocol_version"],
        "server_info_clean": row["server_info_clean"] or "",
        "consecutive_failures": row["consecutive_failures"],
        "circuit_open_until": row["circuit_open_until"],
        "last_sync_at": row["last_sync_at"],
        "last_error_code": row["last_error_code"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _public_tool_row(row) -> dict:
    return {
        "id": row["id"],
        "server_id": row["server_id"],
        "raw_name": row["raw_name"],
        "namespaced_name": row["namespaced_name"],
        "title": row["sanitized_title"],
        "description": row["sanitized_description"],
        "inputSchema": json.loads(row["input_schema_json"] or "{}"),
        "annotations": json.loads(row["annotations_json"] or "{}"),
        "fingerprint": row["fingerprint"],
        "approved_fingerprint": row["approved_fingerprint"],
        "risk_level": row["risk_level"],
        "risk_reasons": json.loads(row["risk_reasons_json"] or "[]"),
        "poison_findings": json.loads(row["poison_findings_json"] or "[]"),
        "status": row["status"],
        "last_seen_at": row["last_seen_at"],
    }


async def _user_exists(db, username: str) -> bool:
    async with db.execute("SELECT 1 FROM users WHERE username = ?", (username,)) as cur:
        return (await cur.fetchone()) is not None


async def list_servers(username: str) -> list[dict]:
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> list[dict]:
            async with db.execute(
                "SELECT * FROM external_mcp_servers WHERE username = ? ORDER BY created_at ASC",
                (username,),
            ) as cur:
                return [_public_server_row(r) for r in await cur.fetchall()]

        return await _run_with_external_tables(db, _op)


async def get_server_internal(username: str, server_id: str) -> dict | None:
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> dict | None:
            async with db.execute(
                "SELECT * FROM external_mcp_servers WHERE id = ? AND username = ?",
                (server_id, username),
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

        return await _run_with_external_tables(db, _op)


async def create_server(
    username: str,
    *,
    display_name: str,
    endpoint_url: str,
    auth_type: str = "none",
    auth_header_name: str | None = None,
    credential: str | None = None,
) -> dict:
    clean_url = normalize_mcp_endpoint_url(endpoint_url)
    clean_name = (display_name or "").strip()[:64]
    if not clean_name:
        raise ValueError("missing_display_name")
    if auth_type not in ("none", "bearer", "api_key_header"):
        raise ValueError("invalid_auth_type")
    hdr = validate_auth_header_name(auth_header_name) if auth_type == "api_key_header" else None
    if auth_type == "api_key_header" and not hdr:
        raise ValueError("missing_auth_header")
    ct = kid = None
    last4 = ""
    if auth_type != "none":
        if not isinstance(credential, str) or not credential.strip():
            raise ValueError("missing_credential")
        ct, kid, last4 = encrypt_credential(credential.strip(), username, clean_url, auth_type, hdr)

    now = _now_iso()
    server_id = uuid.uuid4().hex
    slug = _make_slug(clean_name, server_id)
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> dict:
            await db.execute("BEGIN IMMEDIATE")
            if not await _user_exists(db, username):
                await db.rollback()
                raise ValueError("user_not_found")
            await db.execute(
                """INSERT INTO external_mcp_servers
                   (id, username, display_name, slug, endpoint_url, auth_type, auth_header_name,
                    cred_ciphertext, cred_key_id, cred_last4, enabled, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'pending', ?, ?)""",
                (server_id, username, clean_name, slug, clean_url, auth_type, hdr, ct, kid, last4, now, now),
            )
            await db.commit()
            async with db.execute("SELECT * FROM external_mcp_servers WHERE id = ? AND username = ?", (server_id, username)) as cur:
                return _public_server_row(await cur.fetchone())

        return await _run_with_external_tables(db, _op)


async def update_server(
    username: str,
    server_id: str,
    *,
    display_name: str | None = None,
    endpoint_url: str | None = None,
    auth_type: str | None = None,
    auth_header_name: str | None = None,
    credential: str | None = None,
    enabled: bool | None = None,
) -> dict | None:
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> dict | None:
            await db.execute("BEGIN IMMEDIATE")
            async with db.execute("SELECT * FROM external_mcp_servers WHERE id = ? AND username = ?", (server_id, username)) as cur:
                row = await cur.fetchone()
            if row is None:
                await db.rollback()
                return None
            old_url = row["endpoint_url"]
            old_auth = row["auth_type"]
            old_hdr = row["auth_header_name"]
            new_name = (display_name.strip()[:64] if isinstance(display_name, str) and display_name.strip() else row["display_name"])
            new_url = normalize_mcp_endpoint_url(endpoint_url) if endpoint_url is not None else old_url
            new_auth = auth_type if auth_type is not None else old_auth
            if new_auth not in ("none", "bearer", "api_key_header"):
                await db.rollback()
                raise ValueError("invalid_auth_type")
            new_hdr = (
                validate_auth_header_name(auth_header_name if auth_header_name is not None else old_hdr)
                if new_auth == "api_key_header"
                else None
            )
            if new_auth == "api_key_header" and not new_hdr:
                await db.rollback()
                raise ValueError("missing_auth_header")

            url_or_auth_changed = (new_url != old_url) or (new_auth != old_auth) or (new_hdr != old_hdr)
            ct, kid, last4 = row["cred_ciphertext"], row["cred_key_id"], row["cred_last4"]
            if new_auth == "none":
                ct, kid, last4 = None, None, ""
            elif credential is not None:
                if not isinstance(credential, str) or not credential.strip():
                    await db.rollback()
                    raise ValueError("missing_credential")
                ct, kid, last4 = encrypt_credential(credential.strip(), username, new_url, new_auth, new_hdr)
            elif url_or_auth_changed:
                await db.rollback()
                raise ValueError("credential_reentry_required")

            new_enabled = row["enabled"] if enabled is None else (1 if enabled else 0)
            new_status = row["status"]
            if not new_enabled:
                new_status = "disabled"
            elif url_or_auth_changed or new_status == "disabled":
                new_status = "pending"

            now = _now_iso()
            await db.execute(
                """UPDATE external_mcp_servers
                   SET display_name=?, endpoint_url=?, auth_type=?, auth_header_name=?,
                       cred_ciphertext=?, cred_key_id=?, cred_last4=?, enabled=?, status=?, updated_at=?
                   WHERE id=? AND username=?""",
                (new_name, new_url, new_auth, new_hdr, ct, kid, last4, new_enabled, new_status, now, server_id, username),
            )
            if url_or_auth_changed:
                await db.execute(
                    "UPDATE external_action_cards SET status='invalidated', updated_at=? WHERE owner_username=? AND server_id=? AND status='pending'",
                    (now, username, server_id),
                )
            if new_url != old_url:
                await db.execute(
                    """UPDATE external_mcp_tools
                       SET status='disabled', approved_fingerprint=NULL, updated_at=?
                       WHERE username=? AND server_id=? AND status NOT IN ('quarantined_poison', 'removed')""",
                    (now, username, server_id),
                )
            await db.commit()
            async with db.execute("SELECT * FROM external_mcp_servers WHERE id = ? AND username = ?", (server_id, username)) as cur:
                return _public_server_row(await cur.fetchone())

        return await _run_with_external_tables(db, _op)


async def delete_server(username: str, server_id: str) -> bool:
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:

        async def _op() -> bool:
            await db.execute("BEGIN IMMEDIATE")
            cur = await db.execute("DELETE FROM external_mcp_servers WHERE id = ? AND username = ?", (server_id, username))
            if cur.rowcount == 0:
                await db.rollback()
                return False
            await db.execute("DELETE FROM external_mcp_tools WHERE server_id = ? AND username = ?", (server_id, username))
            await db.execute(
                "UPDATE external_action_cards SET status='invalidated', updated_at=? WHERE owner_username=? AND server_id=? AND status='pending'",
                (_now_iso(), username, server_id),
            )
            await db.commit()
            return True

        return await _run_with_external_tables(db, _op)


async def sync_discovered_tools(
    username: str,
    server_id: str,
    slug: str,
    raw_tools: list[dict],
    *,
    protocol_version: str = "",
    server_info_clean: str = "",
) -> dict:
    sanitized = ext_tool_security.sanitize_external_tool_manifest(slug, raw_tools)
    accepted = sanitized.get("accepted_tools") or []
    rejected = sanitized.get("rejected_tools") or []
    now = _now_iso()

    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> tuple[list[dict], list[str]]:
            local_rug_pulled: list[str] = []
            await db.execute("BEGIN IMMEDIATE")
            if not await _user_exists(db, username):
                await db.rollback()
                raise ValueError("user_not_found")
            async with db.execute(
                "SELECT * FROM external_mcp_tools WHERE username = ? AND server_id = ?",
                (username, server_id),
            ) as cur:
                existing_map = {r["raw_name"]: dict(r) for r in await cur.fetchall()}

            seen_raw = set()
            for tool in accepted:
                raw_name = str(tool.get("name") or "")
                if not raw_name:
                    continue
                seen_raw.add(raw_name)
                ns_name = str(tool.get("namespaced_name") or "").replace("__", "_")[:64]
                sanitized_title = str(tool.get("title") or "")[:64]
                sanitized_desc = str(tool.get("description") or "")[:1000]
                schema_obj = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {}
                ann_obj = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
                fp_src = {
                    "name": raw_name,
                    "title": sanitized_title,
                    "description": sanitized_desc,
                    "inputSchema": schema_obj,
                    "annotations": ann_obj,
                }
                raw_orig = next((t for t in raw_tools if isinstance(t, dict) and str(t.get("name") or "").strip() == raw_name), fp_src)
                fp = ext_tool_security.compute_tool_fingerprint(fp_src)
                risk_info = ext_tool_security.classify_external_tool_risk(raw_orig)
                risk_san = ext_tool_security.classify_external_tool_risk(fp_src)
                _rank = {"read_only": 1, "confirm_write": 2, "confirm_destructive": 3, "forbidden": 4}
                if _rank.get(risk_san.get("risk_level"), 2) > _rank.get(risk_info.get("risk_level"), 2):
                    risk_info = risk_san
                risk_level = risk_info.get("risk_level") or "confirm_write"
                if risk_level not in ("read_only", "confirm_write", "confirm_destructive", "forbidden"):
                    risk_level = "confirm_write"
                risk_reasons = json.dumps(risk_info.get("reasons") or [], ensure_ascii=False)
                schema_json = json.dumps(tool.get("inputSchema") or {}, ensure_ascii=False)
                ann_json = json.dumps(tool.get("annotations") or {}, ensure_ascii=False)

                old = existing_map.get(raw_name)
                if old is None:
                    init_status = "quarantined_poison" if risk_level == "forbidden" else "disabled"
                    tid = uuid.uuid4().hex
                    await db.execute(
                        """INSERT INTO external_mcp_tools
                           (id, server_id, username, raw_name, namespaced_name, sanitized_title,
                            sanitized_description, input_schema_json, annotations_json, fingerprint,
                            approved_fingerprint, risk_level, risk_reasons_json, poison_findings_json,
                            status, last_seen_at, created_at, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, '[]', ?, ?, ?, ?)""",
                        (tid, server_id, username, raw_name, ns_name, str(tool.get("title") or "")[:64],
                         str(tool.get("description") or "")[:1000], schema_json, ann_json, fp,
                         risk_level, risk_reasons, init_status, now, now, now),
                    )
                else:
                    pinned_obj = {
                        "name": old["raw_name"],
                        "description": old["sanitized_description"],
                        "inputSchema": json.loads(old["input_schema_json"] or "{}"),
                        "annotations": json.loads(old["annotations_json"] or "{}"),
                        "fingerprint": old["approved_fingerprint"] or old["fingerprint"],
                    }
                    curr_obj = {**fp_src, "fingerprint": fp}
                    drift = ext_tool_security.detect_rug_pull(pinned_obj, curr_obj)
                    new_status = old["status"]
                    if risk_level == "forbidden":
                        new_status = "quarantined_poison"
                    elif drift.get("changed"):
                        new_status = "quarantined_rug_pull"
                        local_rug_pulled.append(raw_name)
                        await db.execute(
                            "UPDATE external_action_cards SET status='invalidated', updated_at=? WHERE owner_username=? AND tool_id=? AND status='pending'",
                            (now, username, old["id"]),
                        )
                    await db.execute(
                        """UPDATE external_mcp_tools
                           SET namespaced_name=?, sanitized_title=?, sanitized_description=?,
                               input_schema_json=?, annotations_json=?, fingerprint=?,
                               risk_level=?, risk_reasons_json=?, status=?, last_seen_at=?, updated_at=?
                           WHERE id=? AND username=?""",
                        (ns_name, str(tool.get("title") or "")[:64], str(tool.get("description") or "")[:1000],
                         schema_json, ann_json, fp, risk_level, risk_reasons, new_status, now, now, old["id"], username),
                    )

            for raw_name, old in existing_map.items():
                if raw_name not in seen_raw:
                    await db.execute(
                        "UPDATE external_mcp_tools SET status='removed', updated_at=? WHERE id=? AND username=?",
                        (now, old["id"], username),
                    )

            srv_status = "degraded" if local_rug_pulled else "active"
            await db.execute(
                """UPDATE external_mcp_servers
                   SET status=?, protocol_version=?, server_info_clean=?, consecutive_failures=0,
                       circuit_open_until=NULL, last_sync_at=?, last_error_code=NULL, updated_at=?
                   WHERE id=? AND username=?""",
                (srv_status, protocol_version[:32], server_info_clean[:64], now, now, server_id, username),
            )
            await db.commit()
            async with db.execute(
                "SELECT * FROM external_mcp_tools WHERE username = ? AND server_id = ? ORDER BY raw_name ASC",
                (username, server_id),
            ) as cur:
                local_synced = [_public_tool_row(r) for r in await cur.fetchall()]
            return local_synced, local_rug_pulled

        synced, rug_pulled = await _run_with_external_tables(db, _op)

    return {
        "tools": synced,
        "rejected": rejected,
        "rug_pulled": rug_pulled,
        "poison_detected": bool(sanitized.get("poison_detected")),
        "warnings": sanitized.get("warnings") or [],
    }


async def approve_tool(username: str, server_id: str, tool_name: str, *, enable: bool = True) -> dict | None:
    now = _now_iso()
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> dict | None:
            await db.execute("BEGIN IMMEDIATE")
            async with db.execute(
                "SELECT * FROM external_mcp_tools WHERE username=? AND server_id=? AND raw_name=?",
                (username, server_id, tool_name),
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                await db.rollback()
                return None
            if row["risk_level"] == "forbidden" or row["status"] == "quarantined_poison":
                await db.rollback()
                raise ValueError("tool_forbidden")
            new_status = "active" if enable else "disabled"
            approved_fp = row["fingerprint"] if enable else row["approved_fingerprint"]
            await db.execute(
                "UPDATE external_mcp_tools SET status=?, approved_fingerprint=?, updated_at=? WHERE id=? AND username=?",
                (new_status, approved_fp, now, row["id"], username),
            )
            await db.commit()
            async with db.execute("SELECT * FROM external_mcp_tools WHERE id=? AND username=?", (row["id"], username)) as cur:
                return _public_tool_row(await cur.fetchone())

        return await _run_with_external_tables(db, _op)


async def list_tools_for_server(username: str, server_id: str) -> list[dict]:
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> list[dict]:
            async with db.execute(
                "SELECT * FROM external_mcp_tools WHERE username=? AND server_id=? ORDER BY raw_name ASC",
                (username, server_id),
            ) as cur:
                return [_public_tool_row(r) for r in await cur.fetchall()]

        return await _run_with_external_tables(db, _op)


async def list_active_tools_for_turn(username: str) -> tuple[list[dict], dict[str, dict]]:
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op():
            async with db.execute(
                """SELECT t.*, s.display_name AS server_display_name, s.slug AS server_slug,
                          s.status AS server_status, s.consecutive_failures,
                          s.circuit_open_until, s.cooldown_ms, s.endpoint_url,
                          s.auth_type, s.auth_header_name, s.cred_ciphertext, s.cred_key_id
                   FROM external_mcp_tools t
                   JOIN external_mcp_servers s ON s.id = t.server_id AND s.username = t.username
                   WHERE t.username = ? AND t.status = 'active' AND t.approved_fingerprint = t.fingerprint
                     AND t.risk_level != 'forbidden' AND s.enabled = 1""",
                (username,),
            ) as cur:
                return await cur.fetchall()

        rows = await _run_with_external_tables(db, _op)

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    catalog: list[dict] = []
    health_map: dict[str, dict] = {}
    for r in rows:
        slug = r["server_slug"]
        if slug not in health_map:
            st = "closed"
            open_ms = 0
            if r["server_status"] == "circuit_open":
                if r["circuit_open_until"]:
                    try:
                        open_ms = int(datetime.fromisoformat(r["circuit_open_until"]).timestamp() * 1000)
                    except ValueError:
                        open_ms = 0
                st = "half_open" if (open_ms == 0 or now_ms >= open_ms) else "open"
            health_map[slug] = {
                "state": st,
                "consecutive_failures": int(r["consecutive_failures"] or 0),
                "open_until_ms": open_ms,
                "cooldown_ms": int(r["cooldown_ms"] or 0),
                "probe_in_flight": False,
            }
        catalog.append({
            "id": r["id"],
            "server_id": r["server_id"],
            "server_owner": r["username"],
            "server_display_name": r["server_display_name"],
            "server_slug": slug,
            "endpoint_url": r["endpoint_url"],
            "auth_type": r["auth_type"],
            "auth_header_name": r["auth_header_name"],
            "cred_ciphertext": r["cred_ciphertext"],
            "cred_key_id": r["cred_key_id"],
            "name": r["raw_name"],
            "namespaced_name": r["namespaced_name"],
            "title": r["sanitized_title"],
            "description": r["sanitized_description"],
            "inputSchema": json.loads(r["input_schema_json"] or "{}"),
            "annotations": json.loads(r["annotations_json"] or "{}"),
            "fingerprint": r["fingerprint"],
            "approved_fingerprint": r["approved_fingerprint"],
            "access_mode": r["risk_level"],
            "risk_level": r["risk_level"],
            "untrusted": True,
        })
    return catalog, health_map


async def update_server_health(username: str, server_id: str, health_state: dict, error_code: str | None = None) -> None:
    st = str((health_state or {}).get("state") or "closed").strip().lower()
    srv_status = "circuit_open" if st in ("open", "half_open") else "active"
    fails = int((health_state or {}).get("consecutive_failures") or 0)
    cooldown_ms = int((health_state or {}).get("cooldown_ms") or 0)
    open_until_ms = (health_state or {}).get("open_until_ms")
    open_iso = None
    if isinstance(open_until_ms, (int, float)) and open_until_ms > 0:
        open_iso = datetime.fromtimestamp(open_until_ms / 1000.0, tz=timezone.utc).isoformat()
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:

        async def _op() -> None:
            await db.execute(
                """UPDATE external_mcp_servers
                   SET status=CASE WHEN status='disabled' THEN 'disabled' ELSE ? END,
                       consecutive_failures=?, circuit_open_until=?, cooldown_ms=?,
                       last_error_code=?, updated_at=?
                   WHERE id=? AND username=?""",
                (srv_status, fails, open_iso, cooldown_ms, error_code, _now_iso(), server_id, username),
            )
            await db.commit()

        await _run_with_external_tables(db, _op)


async def create_action_card(
    owner_username: str,
    conversation_id: str,
    tool_entry: dict,
    args: dict,
    summary: dict,
) -> dict:
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    expires_at = (now_dt + timedelta(minutes=_ACTION_CARD_TTL_MINUTES)).isoformat()
    card_id = uuid.uuid4().hex
    nonce = secrets.token_hex(16)
    args_json = json.dumps(args, sort_keys=True, ensure_ascii=False)
    args_sha = canonical_args_sha256(args)
    risk_level = tool_entry.get("risk_level")
    if risk_level not in ("confirm_write", "confirm_destructive"):
        risk_level = "confirm_write"
    fp = str(tool_entry.get("approved_fingerprint") or tool_entry.get("fingerprint") or "")
    card_payload = {
        **summary,
        "type": "card",
        "subtype": "external_action",
        "source": summary.get("title") or "外部操作",
        "card_id": card_id,
        "status": "pending",
        "expires_at": expires_at,
        "error": False,
    }
    summary_json = json.dumps(card_payload, ensure_ascii=False)
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:

        async def _op() -> None:
            await db.execute("BEGIN IMMEDIATE")
            if not await _user_exists(db, owner_username):
                await db.rollback()
                raise ValueError("user_not_found")
            await db.execute(
                """INSERT INTO external_action_cards
                   (id, owner_username, conversation_id, server_id, tool_id, namespaced_name,
                    risk_level, tool_fingerprint, args_json, args_sha256, request_nonce,
                    summary_json, status, result_text, expires_at, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', '', ?, ?, ?)""",
                (card_id, owner_username, conversation_id or "", tool_entry["server_id"],
                 tool_entry["id"], tool_entry["namespaced_name"], risk_level, fp,
                 args_json, args_sha, nonce, summary_json, expires_at, now, now),
            )
            await db.commit()

        await _run_with_external_tables(db, _op)
    return card_payload


async def get_action_card(owner_username: str, card_id: str) -> dict | None:
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> dict | None:
            async with db.execute(
                "SELECT * FROM external_action_cards WHERE id = ? AND owner_username = ?",
                (card_id, owner_username),
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

        return await _run_with_external_tables(db, _op)


async def list_action_cards_for_conversation(
    owner_username: str,
    conversation_id: str,
    limit: int = 20,
) -> list[dict]:
    owner = str(owner_username or "").strip()
    conv_id = str(conversation_id or "").strip()
    if not owner or not conv_id:
        return []
    try:
        safe_limit = int(limit)
    except (TypeError, ValueError):
        safe_limit = 20
    safe_limit = max(1, min(safe_limit, 100))
    now = _now_iso()
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> list[dict]:
            async with db.execute(
                """SELECT id, conversation_id, server_id, tool_id, namespaced_name,
                          risk_level, summary_json, status, result_text,
                          expires_at, created_at, updated_at
                   FROM external_action_cards
                   WHERE owner_username = ? AND conversation_id = ?
                   ORDER BY created_at DESC, id DESC
                   LIMIT ?""",
                (owner, conv_id, safe_limit),
            ) as cur:
                rows = list(await cur.fetchall())
            rows.reverse()
            cards: list[dict] = []
            for row in rows:
                try:
                    parsed = json.loads(row["summary_json"] or "{}")
                except (TypeError, ValueError):
                    parsed = {}
                summary = parsed if isinstance(parsed, dict) else {}
                live_status = str(row["status"] or "pending")
                expires_at = str(row["expires_at"] or "")
                if live_status == "pending" and expires_at and expires_at <= now:
                    live_status = "expired"
                raw_points = summary.get("points")
                points = raw_points if isinstance(raw_points, list) else []
                cards.append({
                    **summary,
                    "type": "card",
                    "subtype": "external_action",
                    "card_id": row["id"],
                    "conversation_id": row["conversation_id"],
                    "namespaced_name": row["namespaced_name"],
                    "risk_level": summary.get("risk_level") or row["risk_level"],
                    "source": summary.get("source") or summary.get("title") or "外部操作",
                    "points": points,
                    "status": live_status,
                    "result_text": row["result_text"] or "",
                    "expires_at": expires_at,
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                    "error": False,
                })
            return cards

        return await _run_with_external_tables(db, _op)


async def claim_action_card_for_execution(owner_username: str, card_id: str) -> tuple[dict | None, str]:
    now = _now_iso()
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
        db.row_factory = aiosqlite.Row

        async def _op() -> tuple[dict | None, str]:
            await db.execute("BEGIN IMMEDIATE")
            async with db.execute(
                """SELECT c.*, t.status AS tool_status, t.fingerprint AS curr_fp,
                          t.approved_fingerprint AS appr_fp, t.raw_name, t.risk_level AS curr_risk,
                          s.enabled AS server_enabled, s.endpoint_url, s.auth_type,
                          s.auth_header_name, s.cred_ciphertext, s.cred_key_id
                   FROM external_action_cards c
                   JOIN external_mcp_tools t ON t.id = c.tool_id AND t.username = c.owner_username
                   JOIN external_mcp_servers s ON s.id = c.server_id AND s.username = c.owner_username
                   WHERE c.id = ? AND c.owner_username = ?""",
                (card_id, owner_username),
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                await db.rollback()
                return None, "not_found"
            if row["status"] != "pending":
                await db.rollback()
                return None, "replay"
            if row["expires_at"] <= now:
                await db.execute(
                    "UPDATE external_action_cards SET status='expired', updated_at=? WHERE id=? AND owner_username=? AND status='pending'",
                    (now, card_id, owner_username),
                )
                await db.commit()
                return None, "expired"
            if not row["server_enabled"] or row["tool_status"] != "active" or row["curr_risk"] == "forbidden":
                await db.rollback()
                return None, "tool_unavailable"
            if (
                not hmac.compare_digest(row["tool_fingerprint"], row["curr_fp"])
                or not row["appr_fp"]
                or not hmac.compare_digest(row["tool_fingerprint"], row["appr_fp"])
            ):
                await db.execute(
                    "UPDATE external_action_cards SET status='invalidated', updated_at=? WHERE id=? AND owner_username=? AND status='pending'",
                    (now, card_id, owner_username),
                )
                await db.commit()
                return None, "rug_pull"
            args = json.loads(row["args_json"] or "{}")
            if not hmac.compare_digest(canonical_args_sha256(args), row["args_sha256"]):
                await db.rollback()
                return None, "args_mismatch"
            upd = await db.execute(
                """UPDATE external_action_cards SET status='executing', updated_at=?
                   WHERE id=? AND owner_username=? AND status='pending' AND expires_at > ?
                     AND tool_fingerprint=? AND args_sha256=? AND request_nonce=?""",
                (now, card_id, owner_username, now, row["tool_fingerprint"], row["args_sha256"], row["request_nonce"]),
            )
            if upd.rowcount != 1:
                await db.rollback()
                return None, "replay"
            await db.commit()
            return dict(row), ""

        return await _run_with_external_tables(db, _op)


async def finalize_action_card(owner_username: str, card_id: str, status: str, result_text: str) -> None:
    if status not in ("executed", "failed", "cancelled"):
        status = "failed"
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:

        async def _op() -> None:
            await db.execute(
                "UPDATE external_action_cards SET status=?, result_text=?, updated_at=? WHERE id=? AND owner_username=?",
                (status, str(result_text or "")[:1800], _now_iso(), card_id, owner_username),
            )
            await db.commit()

        await _run_with_external_tables(db, _op)


async def cancel_action_card(owner_username: str, card_id: str) -> tuple[bool, str]:
    now = _now_iso()
    async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:

        async def _op() -> tuple[bool, str]:
            await db.execute("BEGIN IMMEDIATE")
            upd = await db.execute(
                "UPDATE external_action_cards SET status='cancelled', updated_at=? WHERE id=? AND owner_username=? AND status='pending'",
                (now, card_id, owner_username),
            )
            if upd.rowcount == 1:
                await db.commit()
                return True, "cancelled"
            async with db.execute(
                "SELECT status FROM external_action_cards WHERE id=? AND owner_username=?",
                (card_id, owner_username),
            ) as cur:
                row = await cur.fetchone()
            await db.rollback()
            if row is None:
                return False, "not_found"
            return False, "already_resolved"

        return await _run_with_external_tables(db, _op)
SEARCH_EXTERNAL_TOOLS_DESC = "按关键词搜索用户已启用的外部工具能力目录；只读，不产生副作用。"

SEARCH_EXTERNAL_TOOLS_OPENAI = {
    "type": "function",
    "function": {
        "name": "search_external_tools",
        "description": SEARCH_EXTERNAL_TOOLS_DESC,
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "要查找的外部能力关键词"},
            },
            "required": ["query"],
        },
    },
}

SEARCH_EXTERNAL_TOOLS_ANTHROPIC = {
    "name": "search_external_tools",
    "description": SEARCH_EXTERNAL_TOOLS_DESC,
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "要查找的外部能力关键词"},
        },
        "required": ["query"],
    },
}


def _strip_bold_markers(text: str, max_len: int = 500) -> str:
    cleaned = str(text or "")
    for _ in range(6):
        nxt = _BOLD_TAG_RE.sub("", cleaned).replace("**", "").replace("__", "")
        if nxt == cleaned:
            break
        cleaned = nxt
    cleaned = " ".join(cleaned.split())
    return cleaned[:max_len]


def _format_external_tool_description(entry: dict) -> str:
    raw_srv = (
        entry.get("server_display_name")
        or entry.get("server_name")
        or entry.get("server_slug")
        or "外部服务"
    )
    srv = _strip_bold_markers(str(raw_srv or "").replace("[", "").replace("]", ""), 32).strip()
    if not srv:
        srv = "外部服务"
    risk = str(entry.get("risk_level") or entry.get("access_mode") or "").strip().lower()
    tag = "只读" if risk == "read_only" else "写操作需确认"
    name = str(entry.get("namespaced_name") or "")
    body = _strip_bold_markers(entry.get("description") or entry.get("title") or name, 500)
    prefix = f"[{srv} | {tag}]"
    if body.startswith(prefix):
        combined = body
    elif body:
        combined = f"{prefix} {body}"
    else:
        combined = prefix
    return _strip_bold_markers(combined, 500)


def normalize_ext_schema(raw) -> dict:
    """Return a deep-copied JSON object schema safe for OpenAI/Anthropic APIs."""
    from copy import deepcopy
    schema = deepcopy(raw) if isinstance(raw, dict) else {}
    if schema.get("type") != "object":
        schema["type"] = "object"
    if not isinstance(schema.get("properties"), dict):
        schema["properties"] = {}
    return schema


def openai_external_tool_schema(entry: dict) -> dict:
    name = str(entry.get("namespaced_name") or "")
    desc = _format_external_tool_description(entry)
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": desc,
            "parameters": normalize_ext_schema(entry.get("inputSchema")),
        },
    }


def anthropic_external_tool_schema(entry: dict) -> dict:
    name = str(entry.get("namespaced_name") or "")
    desc = _format_external_tool_description(entry)
    return {
        "name": name,
        "description": desc,
        "input_schema": normalize_ext_schema(entry.get("inputSchema")),
    }
