"""Local 91 demo only. User-scoped Windows DPAPI, not production KMS."""
import re

import httpx
from fastapi import HTTPException

from judgment_agent.models.maas import ENDPOINT

MODEL = 'qwen3.6-plus'
CREDENTIAL = 'demo-maas-win'
CONTEXT = b'demo:demo-maas-win:aliyun_maas:v1'


def protect(value):
    import win32crypt

    if not re.fullmatch(r'[!-~]{12,512}', value):
        raise ValueError('invalid key')
    return win32crypt.CryptProtectData(value.encode(), 'judgment demo', CONTEXT, None, None, 1)


def reveal(blob):
    import pywintypes
    import win32crypt

    try:
        return win32crypt.CryptUnprotectData(bytes(blob), CONTEXT, None, None, 1)[1].decode()
    except pywintypes.error:
        raise ValueError('credential unavailable') from None


def install(c, key):
    encrypted = protect(key)
    if reveal(encrypted) != key:
        raise ValueError('provider protection failed')
    c.execute("""INSERT INTO public.model_credential
      (tenant_id,id,name,provider,api_base,api_format,api_key_encrypted,scope,created_by,remark)
      VALUES ('demo',%s,'联调千问','aliyun_maas',%s,'openai',%s,'SYSTEM','ops','仅限当前 Windows 用户解密')""",
              (CREDENTIAL, ENDPOINT, encrypted))
    c.execute("""INSERT INTO public.model(tenant_id,id,credential_id,model_id,name)
      VALUES ('demo',%s,%s,%s,'千问 3.6 Plus')""", (MODEL, CREDENTIAL, MODEL))


def probe(connect):
    with connect() as c:
        row = c.execute("""SELECT m.revision AS mr,k.revision AS kr,k.api_key_encrypted,k.api_base
          FROM public.model m JOIN public.model_credential k ON k.tenant_id=m.tenant_id AND k.id=m.credential_id
          WHERE m.tenant_id='demo' AND m.id=%s AND m.model_id=%s AND k.id=%s AND k.scope='SYSTEM'
          AND k.provider='aliyun_maas' AND k.api_format='openai' AND k.api_base=%s""",
                        (MODEL, MODEL, CREDENTIAL, ENDPOINT)).fetchone()
    if not row:
        raise HTTPException(409, '未配置或端点不在许可范围')
    key = reveal(row['api_key_encrypted'])
    status = 'FAIL'
    try:
        with httpx.Client(trust_env=False, timeout=30, follow_redirects=False) as client:
            res = client.post(row['api_base'] + '/chat/completions',
                              headers={'Authorization': 'Bearer ' + key},
                              json={'model': MODEL, 'messages': [{'role': 'user', 'content': 'Reply OK'}],
                                    'max_tokens': 32, 'enable_thinking': False})
            if res.status_code == 200 and res.json()['choices'][0]['message']['content'].strip():
                status = 'PASS'
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        pass
    with connect(write=True) as c:
        if not c.execute("""SELECT 1 FROM public.model_credential WHERE tenant_id='demo' AND id=%s
           AND revision=%s AND api_base=%s AND scope='SYSTEM' FOR UPDATE""",
                         (CREDENTIAL, row['kr'], ENDPOINT)).fetchone():
            raise HTTPException(409, '凭证已变更，请重新测试')
        if c.execute("""UPDATE public.model SET connection_status=%s,last_test_at=now()
           WHERE tenant_id='demo' AND id=%s AND credential_id=%s AND revision=%s AND model_id=%s""",
                     (status, MODEL, CREDENTIAL, row['mr'], MODEL)).rowcount != 1:
            raise HTTPException(409, '模型已变更，请重新测试')
    return {'status': status}
