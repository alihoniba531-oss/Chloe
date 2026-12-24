# -*- coding: utf-8 -*-
"""Stage 1 Chloe 命名重构的离线验收测试。

纯离线：不访问外网、不依赖 git 历史、不读取任何 .env/.env.local 或仓外文件。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from test_novel_p2_r1 import DRIVER

ROOT = Path(__file__).resolve().parents[2]

EXCLUDED_DIR_NAMES = {
    ".git",
    ".venv",
    "node_modules",
    ".next",
    ".build",
    "__pycache__",
    "uploads",
    "studio_data",
    "song_data",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".swiftpm",
    ".local-exports",
    ".claude",
}

EXCLUDED_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".tif", ".tiff",
    ".heic", ".avif", ".pdf",
    ".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac", ".opus",
    ".mp4", ".mov", ".avi", ".mkv", ".webm",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".rar", ".7z", ".zst",
    ".so", ".dylib", ".dll", ".exe", ".o", ".a", ".pyc", ".pyo", ".class",
    ".jar", ".wasm", ".node",
    ".sqlite", ".sqlite3", ".bin", ".dat",
}

AUTH_TS_REL = "frontend/lib/auth.ts"
AUTH_BEGIN_MARKER = "// BEGIN legacy storage migration compatibility"
AUTH_END_MARKER = "// END legacy storage migration compatibility"
SELF_REL = "backend/tests/test_rename_chloe_identity.py"
LEGACY_NAME_PATTERNS = ("fiona", "菲欧娜")


def _has_legacy_name(text: str) -> bool:
    lowered = text.lower()
    return any(pattern in lowered for pattern in LEGACY_NAME_PATTERNS)


def _is_excluded_dir(rel: Path) -> bool:
    if len(rel.parts) >= 2 and rel.parts[0] == "docs" and rel.parts[1] == "tasks":
        return True
    return rel.name in EXCLUDED_DIR_NAMES


def _is_excluded_file(rel: Path) -> bool:
    name = rel.name
    lower = name.lower()
    if rel.as_posix() == SELF_REL:
        return True
    if name in {".git", ".DS_Store", "Thumbs.db"}:
        return True
    if name in {".env", ".env.local"}:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if ".db" in lower:
        return True
    if lower.endswith(tuple(EXCLUDED_SUFFIXES)):
        return True
    return False


def _auth_marker_block_violations(text: str) -> list[tuple[int, str]]:
    lines = text.splitlines()
    begins = [i for i, line in enumerate(lines) if line.strip() == AUTH_BEGIN_MARKER]
    ends = [i for i, line in enumerate(lines) if line.strip() == AUTH_END_MARKER]
    assert len(begins) == 1, "frontend/lib/auth.ts must contain exactly one BEGIN marker"
    assert len(ends) == 1, "frontend/lib/auth.ts must contain exactly one END marker"
    assert begins[0] < ends[0], "legacy storage migration markers are out of order"
    violations: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        if begins[0] <= index <= ends[0]:
            continue
        if _has_legacy_name(line):
            violations.append((index + 1, line))
    return violations


def test_no_active_fiona_filenames_or_content():
    """工作树内活跃路径与文本内容不得残留旧命名。

    唯一例外：frontend/lib/auth.ts 中由精确 BEGIN/END 标记包围的一次性
    localStorage 迁移区块。
    """
    name_hits: list[str] = []
    content_hits: list[str] = []
    auth_checked = False

    for dirpath, dirnames, filenames in os.walk(ROOT):
        current = Path(dirpath)
        rel_dir = current.relative_to(ROOT)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            rel = rel_dir / dirname
            if _is_excluded_dir(rel):
                continue
            kept_dirs.append(dirname)
            if _has_legacy_name(dirname):
                name_hits.append(rel.as_posix())
        dirnames[:] = kept_dirs

        for filename in sorted(filenames):
            rel = rel_dir / filename
            if _is_excluded_file(rel):
                continue
            rel_posix = rel.as_posix()
            if _has_legacy_name(filename):
                name_hits.append(rel_posix)

            path = current / filename
            if path.is_symlink():
                try:
                    path.resolve().relative_to(ROOT)
                except (OSError, ValueError):
                    continue

            if rel_posix == AUTH_TS_REL:
                auth_checked = True
                text = path.read_text(encoding="utf-8")
                for lineno, line in _auth_marker_block_violations(text):
                    content_hits.append(f"{rel_posix}:{lineno}: {line.strip()[:160]}")
                continue

            data = path.read_bytes()
            if b"\0" in data[:8192]:
                continue
            if not any(
                pattern.encode("utf-8") in data.lower()
                for pattern in LEGACY_NAME_PATTERNS
            ):
                continue
            text = data.decode("utf-8", errors="replace")
            for lineno, line in enumerate(text.splitlines(), 1):
                if _has_legacy_name(line):
                    content_hits.append(f"{rel_posix}:{lineno}: {line.strip()[:160]}")

    assert auth_checked, "frontend/lib/auth.ts was not scanned"
    assert not name_hits, (
        "Active filenames or directory names still contain the legacy name:\n"
        + "\n".join(sorted(set(name_hits)))
    )
    assert not content_hits, (
        "Active file content still contains the legacy name:\n"
        + "\n".join(content_hits[:100])
    )


def _probe(script: str):
    if not (ROOT / "frontend" / "node_modules" / "typescript" / "lib" / "typescript.js").is_file():
        pytest.skip("frontend dependencies unavailable: typescript")
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    result = subprocess.run(
        [
            "node", "-e",
            DRIVER + "\n(async()=>{\n" + script + "\n})().catch(e=>{"
            "process.stderr.write(e.stack);process.exitCode=1;});",
            str(ROOT),
        ],
        cwd=ROOT, capture_output=True, text=True, check=False, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "null")


def test_frontend_legacy_storage_migration():
    result = _probe(r"""
function makeStorage(initial) {
  const map = new Map(Object.entries(initial || {}));
  const storage = {
    getItem(key) { const k = String(key); return map.has(k) ? map.get(k) : null; },
    setItem(key, value) { map.set(String(key), String(value)); },
    removeItem(key) { map.delete(String(key)); },
    key(index) { const keys = [...map.keys()]; return index >= 0 && index < keys.length ? keys[index] : null; },
    clear() { map.clear(); },
    dump() {
      const out = {};
      for (const key of [...map.keys()].sort()) out[key] = map.get(key);
      return out;
    },
  };
  Object.defineProperty(storage, 'length', { get() { return map.size; } });
  return storage;
}
function throttledStorage(method, initial) {
  const map = new Map(Object.entries(initial || {}));
  const storage = {
    getItem(key) {
      if (method === 'getItem') throw new Error('getItem failed');
      const k = String(key); return map.has(k) ? map.get(k) : null;
    },
    setItem(key, value) {
      if (method === 'setItem') throw new Error('setItem failed');
      map.set(String(key), String(value));
    },
    removeItem(key) {
      if (method === 'removeItem') throw new Error('removeItem failed');
      map.delete(String(key));
    },
    key(index) {
      if (method === 'key') throw new Error('key failed');
      const keys = [...map.keys()]; return index >= 0 && index < keys.length ? keys[index] : null;
    },
    clear() { map.clear(); },
  };
  Object.defineProperty(storage, 'length', {
    get() { if (method === 'length') throw new Error('length failed'); return map.size; },
  });
  return storage;
}
function install(storage) {
  global.localStorage = storage;
  window.localStorage = storage;
}
const auth = load('lib/auth.ts');
assert.equal(typeof auth.migrateLegacyStorageKeys, 'function');

const fixedTargets = {
  fiona_user: 'chloe_user',
  fiona_balance: 'chloe_balance',
  fiona_image_model: 'chloe_image_model',
  fiona_chat_model_rev: 'chloe_chat_model_rev',
};
const fixedInitial = {
  fiona_user: 'alice',
  fiona_balance: '42',
  fiona_image_model: 'seedream',
  fiona_chat_model_rev: 'rev-9',
};
const prefixPairs = {
  'fiona.desk.v1:alice': ['chloe.desk.v1:alice', '{"open":true}'],
  'fiona_conversation:c-1': ['chloe_conversation:c-1', 'conv-value'],
  'fiona_cost_hint_seen:alice': ['chloe_cost_hint_seen:alice', '1'],
  'fiona_local_watch_notifications:device': ['chloe_local_watch_notifications:device', 'enabled'],
};

// a + b + d: fixed keys, prefixed keys, and non-matching keys in one run.
const firstInitial = { ...fixedInitial, unrelated: 'keep-me', chloe_existing: 'stay', my_fiona_key: 'untouched' };
for (const [oldKey, [, value]] of Object.entries(prefixPairs)) firstInitial[oldKey] = value;
const first = makeStorage(firstInitial);
install(first);
auth.migrateLegacyStorageKeys();
for (const [oldKey, newKey] of Object.entries(fixedTargets)) {
  assert.equal(first.getItem(newKey), fixedInitial[oldKey]);
  assert.equal(first.getItem(oldKey), null);
  assert.equal(Object.prototype.hasOwnProperty.call(first.dump(), oldKey), false);
}
for (const [oldKey, [newKey, value]] of Object.entries(prefixPairs)) {
  assert.equal(first.getItem(newKey), value);
  assert.equal(first.getItem(oldKey), null);
  assert.equal(Object.prototype.hasOwnProperty.call(first.dump(), oldKey), false);
}
assert.equal(first.getItem('unrelated'), 'keep-me');
assert.equal(first.getItem('chloe_existing'), 'stay');
assert.equal(first.getItem('my_fiona_key'), 'untouched');

// c: existing target values win; legacy keys are still removed.
const existingInitial = {};
for (const [oldKey, newKey] of Object.entries(fixedTargets)) {
  existingInitial[oldKey] = `old-fixed-${oldKey}`;
  existingInitial[newKey] = `new-fixed-${newKey}`;
}
for (const [oldKey, [newKey]] of Object.entries(prefixPairs)) {
  existingInitial[oldKey] = `old-prefix-${oldKey}`;
  existingInitial[newKey] = `new-prefix-${newKey}`;
}
const existing = makeStorage(existingInitial);
install(existing);
auth.migrateLegacyStorageKeys();
for (const [oldKey, newKey] of Object.entries(fixedTargets)) {
  assert.equal(existing.getItem(newKey), `new-fixed-${newKey}`);
  assert.equal(existing.getItem(oldKey), null);
}
for (const [oldKey, [newKey]] of Object.entries(prefixPairs)) {
  assert.equal(existing.getItem(newKey), `new-prefix-${newKey}`);
  assert.equal(existing.getItem(oldKey), null);
}

// e: repeated calls are idempotent; replacing or resetting localStorage is re-scanned.
const snapshot = JSON.stringify(first.dump());
auth.migrateLegacyStorageKeys();
auth.migrateLegacyStorageKeys();
assert.equal(JSON.stringify(first.dump()), snapshot);

const switched = makeStorage({
  fiona_user: 'bob',
  fiona_chat_model_rev: 'rev-bob',
  'fiona.desk.v1:bob': 'desk-bob',
  'fiona_local_watch_notifications:laptop': 'yes',
  unrelated2: 'keep',
});
install(switched);
auth.migrateLegacyStorageKeys();
assert.equal(switched.getItem('chloe_user'), 'bob');
assert.equal(switched.getItem('chloe_chat_model_rev'), 'rev-bob');
assert.equal(switched.getItem('chloe.desk.v1:bob'), 'desk-bob');
assert.equal(switched.getItem('chloe_local_watch_notifications:laptop'), 'yes');
assert.equal(switched.getItem('fiona_user'), null);
assert.equal(switched.getItem('fiona_chat_model_rev'), null);
assert.equal(switched.getItem('fiona.desk.v1:bob'), null);
assert.equal(switched.getItem('fiona_local_watch_notifications:laptop'), null);
assert.equal(switched.getItem('unrelated2'), 'keep');

switched.clear();
switched.setItem('fiona_balance', '55');
switched.setItem('fiona_cost_hint_seen:g', 'seen');
install(switched);
auth.migrateLegacyStorageKeys();
assert.equal(switched.getItem('chloe_balance'), '55');
assert.equal(switched.getItem('chloe_cost_hint_seen:g'), 'seen');
assert.equal(switched.getItem('fiona_balance'), null);
assert.equal(switched.getItem('fiona_cost_hint_seen:g'), null);

// f: throwing getItem/setItem/removeItem/key/length must not crash the call.
for (const method of ['getItem', 'setItem', 'removeItem', 'key', 'length']) {
  const bad = throttledStorage(method, {
    fiona_user: 'alice',
    fiona_balance: '1',
    'fiona.desk.v1:alice': 'x',
  });
  install(bad);
  assert.doesNotThrow(() => auth.migrateLegacyStorageKeys(), `throwing ${method}`);
}

process.stdout.write(JSON.stringify({
  ok: true,
  checked: [
    'fixed-keys', 'prefixed-keys', 'existing-target', 'non-matching',
    'idempotent', 'switched-storage', 'reset-storage', 'throwing-storage',
  ],
}));
""")
    assert result["ok"] is True
    assert "throwing-storage" in result["checked"]


def test_backend_chloe_identity_contracts(monkeypatch):
    from byok import crypto
    from byok.errors import NeedsReentryError
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    secret_bytes = bytes(range(32))
    secret_b64 = base64.urlsafe_b64encode(secret_bytes).decode("ascii")
    monkeypatch.setenv("CHLOE_BYOK_SECRET", secret_b64)
    monkeypatch.delenv("CHLOE_BYOK_SECRET_PREVIOUS", raising=False)
    for name in crypto.FORBIDDEN_ENV:
        monkeypatch.delenv(name, raising=False)

    # BYOK encryption roundtrip and domain separation.
    api_key = "sk-chloe-contract-test-key"
    username, provider = "contract-user", "custom"
    base_url = "https://api.example.invalid/v1"
    ciphertext, stored_key_id = crypto.encrypt_key(api_key, username, provider, base_url)
    assert ciphertext[0] == 1
    assert len(stored_key_id) == 16
    expected_key_id = hmac.new(
        secret_bytes, b"chloe:byok:key-id:v1", hashlib.sha256
    ).hexdigest()[:16]
    assert crypto.key_id(secret_bytes) == expected_key_id
    assert stored_key_id == expected_key_id
    old_key_id = hmac.new(
        secret_bytes, b"fiona:byok:key-id:v1", hashlib.sha256
    ).hexdigest()[:16]
    assert stored_key_id != old_key_id
    assert crypto.decrypt_key(ciphertext, stored_key_id, username, provider, base_url) == api_key
    assert crypto._aad("user", "provider", None) == b"chloe:byok:v1|user|provider|"
    assert crypto._aad("user", "provider", base_url) == (
        f"chloe:byok:v1|user|provider|{base_url}".encode()
    )
    with pytest.raises(NeedsReentryError):
        crypto.decrypt_key(ciphertext, old_key_id, username, provider, base_url)
    nonce = b"\x00" * 12
    old_aad = f"fiona:byok:v1|{username}|{provider}|{base_url}".encode()
    old_domain_ciphertext = b"\x01" + nonce + AESGCM(secret_bytes).encrypt(
        nonce, api_key.encode(), old_aad
    )
    with pytest.raises(NeedsReentryError):
        crypto.decrypt_key(old_domain_ciphertext, stored_key_id, username, provider, base_url)

    # Pseudonym domain and plaza legacy hash prefix.
    import auth as auth_module
    from utils.pseudonym import anonymous_id

    pseudo = anonymous_id(username, "plaza-author", length=12)
    derived = hmac.new(
        auth_module.SECRET_KEY.encode("utf-8"), b"chloe:pseudonym:v1", hashlib.sha256
    ).digest()
    expected_pseudo = hmac.new(
        derived, f"plaza-author\0{username}".encode("utf-8"), hashlib.sha256
    ).hexdigest()[:12]
    assert pseudo == expected_pseudo
    old_derived = hmac.new(
        auth_module.SECRET_KEY.encode("utf-8"), b"fiona:pseudonym:v1", hashlib.sha256
    ).digest()
    old_pseudo = hmac.new(
        old_derived, f"plaza-author\0{username}".encode("utf-8"), hashlib.sha256
    ).hexdigest()[:12]
    assert pseudo != old_pseudo
    database_source = (ROOT / "backend" / "database.py").read_text(encoding="utf-8")
    assert '"chloe_plaza_"' in database_source
    assert "fiona_plaza_" not in database_source
    assert pseudo != hashlib.md5(f"chloe_plaza_{username}".encode()).hexdigest()[:12]

    # Default AIGC producer.
    from song import config as song_config

    monkeypatch.delenv("CHLOE_AIGC_PRODUCER", raising=False)
    assert song_config.DEFAULT_AIGC_PRODUCER == "Chloe"
    assert song_config.aigc_producer() == "Chloe"

    # Backup units and deploy script.
    deploy_sh = ROOT / "deploy" / "chloe-backup.sh"
    service = ROOT / "deploy" / "chloe-backup.service"
    timer = ROOT / "deploy" / "chloe-backup.timer"
    assert deploy_sh.is_file()
    assert deploy_sh.stat().st_mode & stat.S_IXUSR
    assert os.access(deploy_sh, os.X_OK)
    assert service.is_file()
    assert timer.is_file()
    service_text = service.read_text(encoding="utf-8")
    timer_text = timer.read_text(encoding="utf-8")
    for token in (
        "/etc/chloe/chloe.env",
        "/opt/chloe/deploy/chloe-backup.sh",
        "User=chloe",
        "Group=chloe",
        "/var/lib/chloe",
        "/var/backups/chloe",
    ):
        assert token in service_text, token
    assert "chloe-backup.service" in timer_text
    assert "chloe" in timer_text.lower()
    assert "fiona" not in service_text.lower()
    assert "fiona" not in timer_text.lower()

    # start-solo.sh contract, preserving local data path defaults.
    start_solo = ROOT / "scripts" / "start-solo.sh"
    assert start_solo.is_file()
    assert start_solo.stat().st_mode & stat.S_IXUSR
    assert os.access(start_solo, os.X_OK)
    solo_text = start_solo.read_text(encoding="utf-8")
    assert "CHLOE_SOLO_USER" in solo_text
    assert "FIONA_" not in solo_text
    assert "fiona" not in solo_text.lower()
    assert "backend/local-avatar.db" in solo_text
    assert "backend/uploads/local-avatar" in solo_text

    # CLAUDE.md size budget.
    assert (ROOT / "CLAUDE.md").stat().st_size <= 30000

    # Auth secret and cookie naming.
    assert isinstance(auth_module.SECRET_KEY, str)
    assert "fiona" not in auth_module.SECRET_KEY.lower()
    router_source = (ROOT / "backend" / "routers" / "auth.py").read_text(encoding="utf-8")
    assert 'key="chloe_token"' in router_source
    assert 'delete_cookie("chloe_token"' in router_source
    assert "fiona" not in router_source.lower()
