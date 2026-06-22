"""
Core logic for the API Switch tool.

Configures third-party API providers for:
  - Claude Code  -> ~/.claude/settings.json   (env: ANTHROPIC_BASE_URL / ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN)
  - Codex CLI    -> ~/.codex/config.toml       (custom model_provider) + ~/.codex/auth.json (OPENAI_API_KEY)

No third-party Python dependencies are required.
"""

from __future__ import annotations

import json
import os
import ssl
import time
import shutil
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, urlsplit

try:
    import tomllib  # py3.11+
except Exception:  # pragma: no cover
    tomllib = None


HOME = Path(os.path.expanduser("~"))
CLAUDE_DIR = HOME / ".claude"
CLAUDE_SETTINGS = CLAUDE_DIR / "settings.json"
CLAUDE_LOCAL_SETTINGS = CLAUDE_DIR / "settings.local.json"
CODEX_DIR = HOME / ".codex"
CODEX_CONFIG = CODEX_DIR / "config.toml"
CODEX_AUTH = CODEX_DIR / "auth.json"

CODEX_PROVIDER_ID = "apiswitch"

CLAUDE_AUTH_TOKEN = "auth_token"
CLAUDE_API_KEY = "api_key"
CLAUDE_AUTH_MODES = {CLAUDE_AUTH_TOKEN, CLAUDE_API_KEY}

CLAUDE_MODEL_PROBES = [
    "sonnet",
    "opus",
    "haiku",
    "claude-sonnet-4-5",
    "claude-opus-4-8",
    "claude-3-5-haiku-20241022",
    "gpt-5.5",
    "gpt-5.1",
    "gpt-5",
]
CODEX_MODEL_PROBES = [
    "gpt-5.5",
    "gpt-5.1",
    "gpt-5",
    "gpt-4.1",
    "gpt-4o",
    "o4-mini",
]


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _now_tag() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def backup_file(path: Path) -> Path | None:
    """Create a timestamped backup of an existing file. Returns the backup path."""
    if not path.exists():
        return None
    bak = path.with_name(f"{path.name}.apiswitch_{_now_tag()}.bak")
    shutil.copy2(path, bak)
    return bak


def normalize_base_url(url: str) -> str:
    return (url or "").strip().rstrip("/")


def codex_base_url(url: str) -> str:
    """Codex needs an OpenAI-compatible base that includes the version path.
    Appends /v1 when the URL has no real path segment."""
    u = normalize_base_url(url)
    if not u:
        return u
    parts = urlsplit(u)
    path = (parts.path or "").strip("/")
    if path == "":
        return u + "/v1"
    return u


def versioned_url(base_url: str, endpoint: str) -> str:
    """Build a v1 endpoint URL without duplicating /v1."""
    u = normalize_base_url(base_url)
    ep = "/" + endpoint.strip("/")
    if not u:
        return ep
    parts = urlsplit(u)
    path = (parts.path or "").rstrip("/")
    if path.endswith("/v1") or path == "/v1":
        return u + ep
    return u + "/v1" + ep


def set_user_env_var(name: str, value: str | None) -> bool:
    """Persist or remove a user-level environment variable.

    Also updates the current process. Returns True on success.
    """
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value
    try:
        if os.name == "nt":
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE
            ) as key:
                if value is None:
                    try:
                        winreg.DeleteValue(key, name)
                    except FileNotFoundError:
                        pass
                else:
                    reg_type = winreg.REG_EXPAND_SZ if "%" in value else winreg.REG_SZ
                    winreg.SetValueEx(key, name, 0, reg_type, value)
            return True
    except Exception:
        if value is None:
            return False
    if value is None:
        return True
    try:
        import subprocess
        # setx writes to HKCU\Environment (user scope), persists across sessions
        subprocess.run(["setx", name, value], capture_output=True, text=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception:
        return False


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return "(empty)"
    if len(key) <= 10:
        return key[:2] + "***"
    return f"{key[:6]}...{key[-4:]}"


def _no_proxy_hosts(base_url: str) -> str:
    host = urlparse(base_url).hostname or ""
    parts = ["localhost", "127.0.0.1", "::1"]
    if host:
        parts.insert(0, host)
        if host.startswith("www."):
            parts.insert(0, host[4:])
    # de-dup preserving order
    seen, out = set(), []
    for p in parts:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return ",".join(out)


# --------------------------------------------------------------------------- #
# Claude Code
# --------------------------------------------------------------------------- #
def _read_json_file(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _merge_claude_config(user_cfg: dict, local_cfg: dict) -> dict:
    """Merge Claude settings with local settings taking precedence."""
    merged = dict(user_cfg or {})
    if local_cfg:
        merged.update(local_cfg)
        merged["env"] = {
            **((user_cfg or {}).get("env", {}) or {}),
            **((local_cfg or {}).get("env", {}) or {}),
        }
    return merged


def read_claude_status() -> dict:
    data = {"configured": False, "base_url": "", "key": "", "model": "",
            "auth_mode": CLAUDE_AUTH_TOKEN, "local_settings": str(CLAUDE_LOCAL_SETTINGS)}
    if not CLAUDE_SETTINGS.exists() and not CLAUDE_LOCAL_SETTINGS.exists():
        env = os.environ
        data["base_url"] = env.get("ANTHROPIC_BASE_URL", "")
        auth_token = env.get("ANTHROPIC_AUTH_TOKEN", "")
        api_key = env.get("ANTHROPIC_API_KEY", "")
        data["auth_mode"] = CLAUDE_AUTH_TOKEN if auth_token else CLAUDE_API_KEY
        data["key"] = auth_token or api_key
        data["model"] = env.get("ANTHROPIC_MODEL", "")
        data["configured"] = bool(data["base_url"] and data["key"])
        return data

    cfg = _merge_claude_config(_read_json_file(CLAUDE_SETTINGS), _read_json_file(CLAUDE_LOCAL_SETTINGS))
    file_env = cfg.get("env", {}) or {}
    proc_env = os.environ
    data["base_url"] = proc_env.get("ANTHROPIC_BASE_URL") or file_env.get("ANTHROPIC_BASE_URL", "")
    auth_token = proc_env.get("ANTHROPIC_AUTH_TOKEN") or file_env.get("ANTHROPIC_AUTH_TOKEN", "")
    api_key = proc_env.get("ANTHROPIC_API_KEY") or file_env.get("ANTHROPIC_API_KEY", "")
    data["auth_mode"] = CLAUDE_AUTH_TOKEN if auth_token else CLAUDE_API_KEY
    data["key"] = auth_token or api_key
    data["model"] = proc_env.get("ANTHROPIC_MODEL") or cfg.get("model", "")
    data["configured"] = bool(data["base_url"] and data["key"])
    return data


def configure_claude(base_url: str, api_key: str, model: str | None = None,
                     auth_mode: str = CLAUDE_AUTH_TOKEN) -> dict:
    """Write Claude Code settings.json. Preserves any unrelated existing keys."""
    base_url = normalize_base_url(base_url)
    api_key = (api_key or "").strip()
    auth_mode = (auth_mode or CLAUDE_AUTH_TOKEN).strip()
    if auth_mode not in CLAUDE_AUTH_MODES:
        auth_mode = CLAUDE_AUTH_TOKEN
    if not base_url or not api_key:
        raise ValueError("Base URL 和 API Key 不能为空")

    CLAUDE_DIR.mkdir(parents=True, exist_ok=True)

    def update_one(path: Path, create: bool) -> tuple[str | None, str | None]:
        if not create and not path.exists():
            return None, None
        cfg = _read_json_file(path)
        bak = backup_file(path)

        env = cfg.get("env", {}) or {}
        no_proxy = _no_proxy_hosts(base_url)
        env.update(
            {
                "ANTHROPIC_BASE_URL": base_url,
                "DISABLE_AUTOUPDATER": "1",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                "HTTPS_PROXY": "",
                "HTTP_PROXY": "",
                "ALL_PROXY": "",
                "NO_PROXY": no_proxy,
            }
        )
        if auth_mode == CLAUDE_API_KEY:
            env["ANTHROPIC_API_KEY"] = api_key
            env.pop("ANTHROPIC_AUTH_TOKEN", None)
        else:
            env["ANTHROPIC_AUTH_TOKEN"] = api_key
            env.pop("ANTHROPIC_API_KEY", None)
        for stale_proxy_key in ("https_proxy", "http_proxy", "all_proxy", "no_proxy"):
            env.pop(stale_proxy_key, None)
        cfg["env"] = env
        if model:
            cfg["model"] = model

        path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        return str(path), str(bak) if bak else None

    settings_path, bak = update_one(CLAUDE_SETTINGS, create=True)
    local_path, bak_local = update_one(CLAUDE_LOCAL_SETTINGS, create=False)

    env_ok = all(
        (
            set_user_env_var("ANTHROPIC_BASE_URL", base_url),
            set_user_env_var("ANTHROPIC_AUTH_TOKEN",
                             api_key if auth_mode == CLAUDE_AUTH_TOKEN else None),
            set_user_env_var("ANTHROPIC_API_KEY",
                             api_key if auth_mode == CLAUDE_API_KEY else None),
        )
    )
    return {
        "path": settings_path,
        "local_path": local_path,
        "backup": bak,
        "backup_local": bak_local,
        "auth_mode": auth_mode,
        "env_set": env_ok,
    }


# --------------------------------------------------------------------------- #
# Codex CLI
# --------------------------------------------------------------------------- #
def _toml_escape_basic(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def _toml_key(k: str) -> str:
    """Render a table/key path segment, quoting when not a bare key."""
    bare = all(c.isalnum() or c in "-_" for c in k) and k != ""
    if bare:
        return k
    # use literal single-quote string when no single quote present, else basic string
    if "'" not in k:
        return f"'{k}'"
    return '"' + _toml_escape_basic(k) + '"'


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return '"' + _toml_escape_basic(str(v)) + '"'


def _dump_toml(data: dict) -> str:
    """Minimal TOML serializer good enough for codex config (nested tables)."""
    lines: list[str] = []

    def is_table(v):
        return isinstance(v, dict)

    def emit_scalars(d: dict):
        for k, v in d.items():
            if not is_table(v):
                lines.append(f"{_toml_key(k)} = {_toml_value(v)}")

    def emit_table(prefix: list[str], d: dict):
        header = ".".join(_toml_key(p) for p in prefix)
        lines.append(f"[{header}]")
        emit_scalars(d)
        for k, v in d.items():
            if is_table(v):
                lines.append("")
                emit_table(prefix + [k], v)

    # top-level scalars first
    emit_scalars(data)
    # then tables
    for k, v in data.items():
        if is_table(v):
            lines.append("")
            emit_table([k], v)
    return "\n".join(lines).strip() + "\n"


def read_codex_status() -> dict:
    data = {"configured": False, "base_url": "", "key": "", "model": "", "provider": "", "wire_api": ""}
    if CODEX_CONFIG.exists() and tomllib is not None:
        try:
            cfg = tomllib.loads(CODEX_CONFIG.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
        data["model"] = cfg.get("model", "")
        data["provider"] = cfg.get("model_provider", "")
        prov = (cfg.get("model_providers", {}) or {}).get(CODEX_PROVIDER_ID, {})
        data["base_url"] = prov.get("base_url", "")
        data["wire_api"] = prov.get("wire_api", "")
    if CODEX_AUTH.exists():
        try:
            auth = json.loads(CODEX_AUTH.read_text(encoding="utf-8"))
            data["key"] = auth.get("OPENAI_API_KEY") or ""
        except Exception:
            pass
    data["configured"] = bool(
        data["provider"] == CODEX_PROVIDER_ID and data["base_url"] and data["key"]
    )
    return data


def configure_codex(
    base_url: str,
    api_key: str,
    model: str = "gpt-5",
    wire_api: str = "responses",
) -> dict:
    """
    Configure Codex CLI to use a third-party OpenAI-compatible endpoint.

    Writes a dedicated [model_providers.apiswitch] block, switches model_provider
    to it, and stores the key in auth.json (OPENAI_API_KEY, API mode).
    Existing unrelated config (project trust, windows sandbox, ...) is preserved.
    """
    base_url = normalize_base_url(base_url)
    api_key = (api_key or "").strip()
    model = (model or "gpt-5").strip()
    wire_api = (wire_api or "responses").strip()
    if not base_url or not api_key:
        raise ValueError("Base URL 和 API Key 不能为空")
    if wire_api not in ("responses", "chat"):
        wire_api = "responses"

    CODEX_DIR.mkdir(parents=True, exist_ok=True)

    cfg = {}
    if CODEX_CONFIG.exists() and tomllib is not None:
        try:
            cfg = tomllib.loads(CODEX_CONFIG.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}

    bak_cfg = backup_file(CODEX_CONFIG)

    cfg["model_provider"] = CODEX_PROVIDER_ID
    cfg["model"] = model
    providers = cfg.get("model_providers", {}) or {}
    providers[CODEX_PROVIDER_ID] = {
        "name": "API Switch",
        "base_url": codex_base_url(base_url),
        "wire_api": wire_api,
        "env_key": "OPENAI_API_KEY",
    }
    cfg["model_providers"] = providers

    CODEX_CONFIG.write_text(_dump_toml(cfg), encoding="utf-8")

    # auth.json -> API key mode (some codex builds read it here too)
    bak_auth = backup_file(CODEX_AUTH)
    auth = {}
    if CODEX_AUTH.exists():
        try:
            auth = json.loads(CODEX_AUTH.read_text(encoding="utf-8"))
        except Exception:
            auth = {}
    auth["OPENAI_API_KEY"] = api_key
    auth["auth_mode"] = "apikey"
    CODEX_AUTH.write_text(json.dumps(auth, indent=2, ensure_ascii=False), encoding="utf-8")

    # The custom provider's env_key is read from the real OS environment, so
    # persist OPENAI_API_KEY as a user-level env var (this is the actual fix
    # for "Missing environment variable: OPENAI_API_KEY").
    env_ok = set_user_env_var("OPENAI_API_KEY", api_key)

    return {
        "config": str(CODEX_CONFIG),
        "auth": str(CODEX_AUTH),
        "backup_config": str(bak_cfg) if bak_cfg else None,
        "backup_auth": str(bak_auth) if bak_auth else None,
        "env_set": env_ok,
    }


# --------------------------------------------------------------------------- #
# Connectivity test
# --------------------------------------------------------------------------- #
def _http(method: str, url: str, headers: dict, body: bytes | None, timeout: float):
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    # bypass any system proxy for the test
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(req, timeout=timeout, context=ctx) if False else opener.open(req, timeout=timeout)


def test_connection(target: str, base_url: str, api_key: str, timeout: float = 15.0,
                    model: str | None = None, auth_mode: str = CLAUDE_AUTH_TOKEN) -> dict:
    """
    Lightweight reachability/auth probe.

    Returns dict: { ok: bool, status: int|None, detail: str, elapsed_ms: int }
    A 200/400/etc. with a sensible JSON body counts as 'reachable'. Auth errors
    (401/403) are reported explicitly so the user knows the key is wrong.
    """
    base_url = normalize_base_url(base_url)
    api_key = (api_key or "").strip()
    if not base_url or not api_key:
        return {"ok": False, "status": None, "detail": "Base URL 或 Key 为空", "elapsed_ms": 0}

    start = time.time()
    try:
        if target == "claude":
            url = base_url + "/v1/messages"
            headers = {
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            if auth_mode == CLAUDE_API_KEY:
                headers["x-api-key"] = api_key
            else:
                headers["authorization"] = f"Bearer {api_key}"
            payload = json.dumps(
                {
                    "model": (model or "claude-3-5-haiku-20241022").strip() or "claude-3-5-haiku-20241022",
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ping"}],
                }
            ).encode()
            resp = _http("POST", url, headers, payload, timeout)
            status = resp.getcode()
            resp.read()
        else:  # codex / openai-compatible
            url = versioned_url(base_url, "models")
            headers = {"authorization": f"Bearer {api_key}", "content-type": "application/json"}
            resp = _http("GET", url, headers, None, timeout)
            status = resp.getcode()
            resp.read()
        elapsed = int((time.time() - start) * 1000)
        return {"ok": True, "status": status, "detail": "连接成功，密钥有效", "elapsed_ms": elapsed}
    except urllib.error.HTTPError as e:
        elapsed = int((time.time() - start) * 1000)
        try:
            raw = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            raw = ""
        if e.code in (401, 403):
            low = raw.lower()
            if "does not allow /v1/messages" in low or "/v1/messages dispatch" in low:
                return {"ok": False, "status": e.code,
                        "detail": "该 Key/分组不允许 Claude Code 的 /v1/messages 协议；请切到 Codex CLI，或换支持 Anthropic/Claude 协议的分组。",
                        "elapsed_ms": elapsed}
            # key is valid but the *probe model* isn't authorized -> endpoint+key OK
            if any(s in low for s in ("no access to model", "model_not_found",
                                      "does not have access", "not allowed to access",
                                      "no permission", "model not found", "unsupported model")):
                return {"ok": True, "status": e.code,
                        "detail": "服务可达，密钥有效（仅测试用的探测模型无权限，不影响你配置的模型）",
                        "elapsed_ms": elapsed}
            return {"ok": False, "status": e.code, "detail": f"鉴权失败（密钥无效或无权限）: {raw}", "elapsed_ms": elapsed}
        if e.code in (400, 404, 405, 422):
            # endpoint reachable, request shape differs -> server is up & key likely fine
            return {"ok": True, "status": e.code, "detail": f"服务可达 (HTTP {e.code})，端点在线", "elapsed_ms": elapsed}
        if e.code == 429:
            return {"ok": True, "status": 429, "detail": "服务可达，但触发限流 (429)", "elapsed_ms": elapsed}
        return {"ok": False, "status": e.code, "detail": f"HTTP {e.code}: {raw}", "elapsed_ms": elapsed}
    except urllib.error.URLError as e:
        elapsed = int((time.time() - start) * 1000)
        return {"ok": False, "status": None, "detail": f"无法连接: {e.reason}", "elapsed_ms": elapsed}
    except Exception as e:  # noqa
        elapsed = int((time.time() - start) * 1000)
        return {"ok": False, "status": None, "detail": f"错误: {e}", "elapsed_ms": elapsed}


def _claude_headers(api_key: str, auth_mode: str) -> dict:
    headers = {
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    if auth_mode == CLAUDE_API_KEY:
        headers["x-api-key"] = api_key
    else:
        headers["authorization"] = f"Bearer {api_key}"
    return headers


def _extract_models(raw: str) -> list[str]:
    try:
        data = json.loads(raw)
    except Exception:
        return []
    items = data.get("data", data if isinstance(data, list) else [])
    out: list[str] = []
    if not isinstance(items, list):
        return out
    for item in items:
        if isinstance(item, str):
            model = item
        elif isinstance(item, dict):
            model = item.get("id") or item.get("name") or item.get("model")
        else:
            model = None
        if model and model not in out:
            out.append(str(model))
    return out


def _rank_models(target: str, models: list[str]) -> list[str]:
    def score(model: str) -> tuple[int, str]:
        m = model.lower()
        if target == "claude":
            if m.startswith("claude-"):
                return (0, m)
            if m in ("sonnet", "opus", "haiku"):
                return (1, m)
            return (2, m)
        if m.startswith("gpt-"):
            return (0, m)
        if m.startswith(("o", "codex-")):
            return (1, m)
        return (2, m)

    return sorted(models, key=score)


def discover_models(target: str, base_url: str, api_key: str, timeout: float = 20.0,
                    auth_mode: str = CLAUDE_AUTH_TOKEN) -> dict:
    """Discover models from the provider, falling back to probing known IDs."""
    base_url = normalize_base_url(base_url)
    api_key = (api_key or "").strip()
    if not base_url or not api_key:
        return {"ok": False, "models": [], "detail": "Base URL 或 Key 为空", "source": "input"}

    start = time.time()
    errors: list[str] = []
    try:
        headers = (
            _claude_headers(api_key, auth_mode)
            if target == "claude"
            else {"authorization": f"Bearer {api_key}", "content-type": "application/json"}
        )
        with _http("GET", versioned_url(base_url, "models"), headers, None, min(timeout, 10.0)) as resp:
            raw = resp.read().decode("utf-8", "replace")
        models = _extract_models(raw)
        if models:
            models = _rank_models(target, models)
            return {
                "ok": True,
                "models": models,
                "detail": f"从 /v1/models 发现 {len(models)} 个模型",
                "source": "models",
                "elapsed_ms": int((time.time() - start) * 1000),
            }
        errors.append("/v1/models 返回中没有模型列表")
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8", "replace")[:180]
        except Exception:
            raw = ""
        errors.append(f"/v1/models HTTP {e.code}: {raw}")
    except Exception as e:
        errors.append(f"/v1/models 不可用: {e}")

    if target == "codex":
        return {
            "ok": False,
            "models": [],
            "detail": "; ".join(errors),
            "source": "models",
            "elapsed_ms": int((time.time() - start) * 1000),
        }

    found: list[str] = []
    probes = CLAUDE_MODEL_PROBES
    per_probe_timeout = max(3.0, min(8.0, timeout / max(len(probes), 1)))
    for model in probes:
        res = test_connection(
            "claude",
            base_url,
            api_key,
            timeout=per_probe_timeout,
            model=model,
            auth_mode=auth_mode,
        )
        if res.get("ok") and res.get("status") == 200:
            found.append(model)

    return {
        "ok": bool(found),
        "models": found,
        "detail": (
            f"/v1/models 不可用，探测到 {len(found)} 个可用模型"
            if found else "; ".join(errors + ["候选模型探测未命中"])
        ),
        "source": "probe",
        "elapsed_ms": int((time.time() - start) * 1000),
    }


def probe_responses_model(base_url: str, api_key: str, model: str,
                          timeout: float = 15.0) -> dict:
    start = time.time()
    try:
        url = versioned_url(base_url, "responses")
        headers = {"authorization": f"Bearer {api_key}", "content-type": "application/json"}
        body = json.dumps({"model": model, "input": "ping", "max_output_tokens": 1}).encode()
        with _http("POST", url, headers, body, timeout) as resp:
            resp.read()
            status = resp.getcode()
        return {"ok": True, "status": status, "detail": "Responses 可用",
                "elapsed_ms": int((time.time() - start) * 1000)}
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            raw = ""
        return {"ok": False, "status": e.code, "detail": raw,
                "elapsed_ms": int((time.time() - start) * 1000)}
    except Exception as e:
        return {"ok": False, "status": None, "detail": str(e),
                "elapsed_ms": int((time.time() - start) * 1000)}


def discover_usable_codex_models(base_url: str, api_key: str,
                                 timeout: float = 45.0) -> dict:
    start = time.time()
    listed = discover_models("codex", base_url, api_key, timeout=min(15.0, timeout))
    candidates = listed.get("models") or CODEX_MODEL_PROBES
    # Keep the probe bounded and biased toward likely Codex/OpenAI text models.
    candidates = [
        m for m in candidates
        if m.lower().startswith(("gpt-", "codex-", "o"))
    ][:12]
    usable: list[str] = []
    rejected: dict[str, str] = {}
    per_timeout = max(5.0, min(12.0, timeout / max(len(candidates), 1)))
    for model in candidates:
        res = probe_responses_model(base_url, api_key, model, timeout=per_timeout)
        if res.get("ok"):
            usable.append(model)
        else:
            rejected[model] = f"HTTP {res.get('status')}: {res.get('detail', '')[:120]}"

    return {
        "ok": bool(usable),
        "models": usable,
        "rejected": rejected,
        "detail": f"探测 Responses 后发现 {len(usable)} 个可用模型",
        "source": "responses_probe",
        "elapsed_ms": int((time.time() - start) * 1000),
    }


if __name__ == "__main__":
    import pprint
    print("Claude:")
    pprint.pprint(read_claude_status())
    print("Codex:")
    pprint.pprint(read_codex_status())
