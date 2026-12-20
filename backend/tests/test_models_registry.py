import pytest
from judgment_agent.core.config import AppConfig, ConfigError, FeatureFlags
from judgment_agent.models.offline import OfflineModel
from judgment_agent.models.registry import ModelConfigError, build_model

OFFLINE = {"provider": "offline", "model_id": "offline-mock", "credential_ref": None,
           "base_url_env": None, "params": {}, "authorized": True}
REAL = {"provider": "deepseek", "model_id": "deepseek-v4-pro-0813",
        "credential_ref": "env:DEEPSEEK_API_KEY", "base_url_env": "DEEPSEEK_BASE_URL",
        "params": {}, "authorized": True}


def test_offline_model_build():
    model = build_model(OFFLINE, AppConfig())
    assert isinstance(model, OfflineModel)


def test_real_model_needs_feature_flag(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://gateway.example.com")
    with pytest.raises(ModelConfigError):
        build_model(REAL, AppConfig(features=FeatureFlags(allow_real_model=False)))


def test_real_model_needs_authorized(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://gateway.example.com")
    spec = dict(REAL, authorized=False)
    with pytest.raises(ModelConfigError):
        build_model(spec, AppConfig(features=FeatureFlags(allow_real_model=True)))


def test_real_model_missing_env_rejected():
    with pytest.raises(ConfigError):
        build_model(REAL, AppConfig(features=FeatureFlags(allow_real_model=True)))
