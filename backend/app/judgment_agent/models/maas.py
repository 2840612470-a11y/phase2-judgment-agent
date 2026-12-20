"""阿里云兼容接口，快照只保存环境变量引用。"""
import os

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from judgment_agent.core.tables import model

ENDPOINT = 'https://ws-ier50sk2pv3u8p21.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'
CODES = ('deepseek-v4-pro', 'qwen3.6-plus')
KEY_ENV = 'JUDGMENT_MAAS_API_KEY'


def install_models(session):
    for code in CODES:
        session.execute(insert(model).values(
            tenant_id='demo', code=code, version=1, provider='aliyun_maas', model_id=code,
            params={'base_url': ENDPOINT}, credential_ref='env:' + KEY_ENV,
            authorized=True, status='published').on_conflict_do_nothing())


def _published(tenant, code, version):
    return select(model).where(model.c.tenant_id == tenant, model.c.code == code,
        model.c.model_id == code, model.c.version == version, model.c.authorized.is_(True),
        model.c.status == 'published', model.c.provider == 'aliyun_maas',
        model.c.credential_ref == 'env:' + KEY_ENV,
        model.c.params['base_url'].astext == ENDPOINT)


def bind_preview(session, snapshot, code):
    tenant = snapshot['tenant_id']
    if tenant != 'demo' or code not in CODES:
        raise ValueError('不支持的试运行模型')
    row = session.execute(_published(tenant, code, 1)).mappings().first()
    if not row:
        raise ValueError('模型未发布、未授权或端点不匹配')
    if not os.getenv(KEY_ENV, '').strip():
        raise ValueError('模型密钥未配置')
    snapshot['preview_model'] = code
    for agent in snapshot['agents'].values():
        agent['model'] = dict(row, params={'base_url': ENDPOINT})


def runtime_model(db, tenant, spec):
    if spec['provider'] != 'aliyun_maas':
        return spec
    code = spec['code']
    if tenant != 'demo' or tenant != spec['tenant_id'] or code not in CODES or spec['model_id'] != code:
        raise ValueError('模型租户或编号不匹配')
    with db.session_factory() as session:
        if not session.scalar(_published(tenant, code, spec['version'])):
            raise ValueError('模型已停用或授权失效')
    return spec
