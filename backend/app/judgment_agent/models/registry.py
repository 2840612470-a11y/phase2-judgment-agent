from agno.models.base import Model
from agno.models.deepseek import DeepSeek

from judgment_agent.core.config import AppConfig, require_env, resolve_secret_ref
from judgment_agent.models.offline import OfflineModel


class ModelConfigError(ValueError):
    pass


def build_model(spec: dict, config: AppConfig, *, role: str = "generic",
                outputs: dict[str, str] | None = None) -> Model:
    provider = spec.get("provider")
    if provider == "offline":
        return OfflineModel(id=spec.get("model_id", "offline-mock"), role=role,
                            outputs=outputs or {})
    if provider == 'aliyun_maas':
        from agno.models.openai import OpenAIChat
        from judgment_agent.models.maas import ENDPOINT, KEY_ENV
        if not config.features.allow_real_model or not spec.get('authorized') or spec.get('credential_ref') != 'env:' + KEY_ENV:
            raise ModelConfigError('未启用或未授权阿里云模型')
        return OpenAIChat(id=spec['model_id'], base_url=ENDPOINT, api_key=require_env(KEY_ENV).strip(),
                          extra_body={"response_format": {"type": "json_object"}} if role != 'generic' else None,
                          role_map={"system": "system", "developer": "system"},
                          timeout=60, max_retries=0)
    if provider == "deepseek":
        if not config.features.allow_real_model:
            raise ModelConfigError("未开启真实模型开关 features.allow_real_model")
        if not spec.get("authorized"):
            raise ModelConfigError("模型未授权")
        base_url = require_env(spec.get("base_url_env") or "DEEPSEEK_BASE_URL")
        if not base_url.startswith("https://"):
            raise ModelConfigError("真实模型端点必须为 HTTPS")
        api_key = resolve_secret_ref(spec.get("credential_ref")) or ""
        if not api_key:
            raise ModelConfigError("缺少模型凭证")
        return DeepSeek(id=spec["model_id"], base_url=base_url, api_key=api_key,
                        timeout=60, max_retries=0)
    raise ModelConfigError(f"不支持的模型提供方: {provider!r}")
