import copy
import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError


class ConfigError(ValueError):
    pass


class DatabaseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dsn_env: str = "JUDGMENT_DATABASE_DSN"
    business_dsn_env: str = "JUDGMENT_BUSINESS_DSN"


class QueueConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_concurrent_units: int = 4
    lease_seconds: int = 30
    max_attempts: int = 3


class McpConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint_env: str = "DATA_SEARCH_MCP_ENDPOINT"
    token_env: str = "DATA_SEARCH_MCP_TOKEN"
    timeout_seconds: float = 60.0


class BusinessConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_url_env: str = "DEMO_BUSINESS_URL"
    token_env: str = "DEMO_BUSINESS_TOKEN"
    timeout_seconds: float = 5.0


class FeatureFlags(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allow_real_model: bool = False
    enable_demo_ui: bool = True


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    database: DatabaseConfig = DatabaseConfig()
    queue: QueueConfig = QueueConfig()
    mcp: McpConfig = McpConfig()
    business: BusinessConfig = BusinessConfig()
    features: FeatureFlags = FeatureFlags()


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "application.yaml"
DEFAULT_ENV_PATH = Path(__file__).resolve().parents[3] / "config" / ".env"


def load_env_file(path: Path | None = None) -> None:
    """读取集中式 .env 到进程环境；已存在的环境变量优先，不覆盖。"""
    env_path = path or Path(os.environ.get("JUDGMENT_ENV_FILE", DEFAULT_ENV_PATH))
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, _, value = text.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def _apply_env(data: dict) -> dict:
    out = copy.deepcopy(data)
    for key, raw in os.environ.items():
        if not key.startswith("JUDGMENT_") or key == "JUDGMENT_CONFIG_PATH":
            continue
        if "__" not in key:
            continue
        parts = key.removeprefix("JUDGMENT_").lower().split("__")
        node = out
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = raw
    return out


def load_config(path: Path | None = None) -> AppConfig:
    cfg_path = path or Path(os.environ.get("JUDGMENT_CONFIG_PATH", DEFAULT_CONFIG_PATH))
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    try:
        return AppConfig.model_validate(_apply_env(data or {}))
    except ValidationError as exc:
        raise ConfigError(f"配置无效: {exc}") from exc


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"缺少环境变量 {name}")
    return value


def resolve_secret_ref(ref: str | None) -> str | None:
    if ref is None:
        return None
    if not ref.startswith("env:"):
        raise ConfigError(f"凭证引用必须是 env:NAME 形式: {ref}")
    return require_env(ref.removeprefix("env:"))
