from contextvars import ContextVar
from time import monotonic
import httpx

http_trace = ContextVar('business_http_trace', default=None)
SAMPLE = {'event_id': 'SAMPLE-CORN', 'version': 'v1'}


def debug_read(label, example):
    """显式授权受控本地调试；未标记的公开方法仅展示签名。"""
    def register(fn):
        fn.debug_read = (label, example)
        return fn
    return register

from judgment_agent.validators.mapping import FieldError, check_write_fields


class BusinessHttpError(RuntimeError):
    pass


def verify_unit(receipt, results, key, unit, fields):
    if not isinstance(results, dict):
        raise BusinessHttpError('缺少独立回读')
    if receipt is None and unit not in results:
        return False
    if (not isinstance(receipt, dict) or receipt.get('receipt_id') != key
            or receipt.get('unit_key') != unit or receipt.get('fields') != fields
            or results.get(unit) != fields):
        raise BusinessHttpError('回执与业务字段不一致，禁止重算')
    return True


class BusinessHttpClient:
    """演示业务服务的 HTTP 适配：只发固定操作枚举，不接受表名/列名/SQL。"""

    def __init__(self, base_url: str, token: str, timeout: float = 5.0, *, pilot=False):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=httpx.Timeout(timeout), trust_env=False,
            headers={"Authorization": f"Bearer {token}", **({'X-Pilot': 'v3'} if pilot else {})})
        self.write_requests = 0

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, *, json_body: dict | None = None,
                 write: bool = False) -> dict:
        if write:
            self.write_requests += 1
        started = monotonic()
        trace = http_trace.get()
        if trace is not None:
            entry = dict(method=method, path=path, body=json_body, status=None)
            trace.append(entry)
        try:
            response = self._client.request(method, path, json=json_body)
            if trace is not None:
                entry.update(status=response.status_code, duration_ms=round((monotonic()-started)*1000))
        except httpx.TimeoutException as exc:
            raise BusinessHttpError("业务服务超时") from exc
        except httpx.HTTPError as exc:
            raise BusinessHttpError("业务服务不可用") from exc
        if response.status_code >= 400:
            raise BusinessHttpError(
                f"业务服务错误 {response.status_code}: {response.text[:120]}")
        return response.json()

    def preview_update(self, rid, node, unit, result):
        path = f'/demo/preview/{rid}'
        change = self._request('POST', path, json_body={"node": node, "unit": unit, "result": result})
        row = self._request('GET', path)
        if node == 'analyst_units':
            actual = {unit:(row.get('analyses') or {}).get(unit)}
            expected = {unit:result['fields']}
        else:
            actual = {k:row[k] for k in change['columns']}
            expected = result['event'] if node=='start' else {change['columns'][0]:{k:v for k,v in result.items() if k!='form'}}
        if not actual or actual != expected or change['after'] != expected:
            raise BusinessHttpError('宽表回读不一致')
        return dict(change, verified=True)

    @debug_read('建档事件', SAMPLE)
    def event_version(self, event_id, version):
        return self.http_get(f'/demo/events/{event_id}/versions/{version}')

    def _evidence(self, kind, event_id, version, **params):
        obj = self._request('POST', '/demo/event-library/query/' + kind,
                            json_body=dict(event_id=event_id, version=version, **params))
        if (not isinstance(obj, dict) or (obj.get('tenant_id'), obj.get('event_id'), obj.get('version'), obj.get('kind'))
                != ('demo', event_id, version, kind) or not isinstance(obj.get('rows'), list)):
            raise BusinessHttpError('业务取数身份或返回结构不符')
        return obj['rows']

    @debug_read('同分类历史候选', {**SAMPLE, 'category':'供给'})
    def history_candidates(self, event_id, version, category):
        return self._evidence('history', event_id, version, category=category)

    @debug_read('图谱候选路径', SAMPLE)
    def graph_candidates(self, event_id, version):
        return self._evidence('graph', event_id, version)

    @debug_read('历史七日行情', {**SAMPLE, 'ids':['H-CORN-01']})
    def market_history(self, event_id, version, ids):
        return self._evidence('market', event_id, version, ids=ids)

    @debug_read('走势参考事件', {**SAMPLE, 'category':'供给','topic':'玉米卸货暂停'})
    def trend_history(self, event_id, version, category, topic):
        return self._evidence('trend', event_id, version, category=category, topic=topic)

    @debug_read('批量查询模块规则', {'request':{'request_id':'c7611523-a4d6-416c-9e71-f5a77bab0692',
        'event_id':'SAMPLE-CORN','business_version':'v1','flow_code':'event-library',
        'scopes':[{'module':'event_library','stages':['event_judge','graph_path','initial_judge','release']}]}})
    def batch_rules(self, request: dict) -> dict:
        return self._request('POST', '/demo/internal/module-rules/batch-resolve', json_body=request)

    def http_get(self, path: str) -> dict:
        import re
        if not re.fullmatch(r'/demo/(?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_-]+', path):
            raise BusinessHttpError('不允许的业务查询路径')
        return self._request('GET', path)

    def read_event(self, event_id: str) -> dict:
        return self._request("GET", f"/demo/events/{event_id}")

    def read_baseline_preview(self, event_id: str, business_version: str = "v1") -> dict:
        return self._request(
            "GET", f"/demo/events/{event_id}/baseline?business_version={business_version}")

    def read_baseline(self, *, task_id: str, event_id: str, business_version: str) -> dict:
        if not task_id or task_id.startswith("dry-"):
            return self.read_baseline_preview(event_id, business_version)
        return self._request("GET", f"/demo/tasks/{task_id}/inputs")

    def create_task(self, *, event_id: str, business_version: str) -> dict:
        return self._request("POST", "/demo/tasks",
                             json_body={"event_id": event_id, "business_version": business_version})

    def write_analysis(self, *, task_id: str, business_version: str, unit_key: str,
                       fields: dict, idempotency_key: str) -> dict:
        try:
            check_write_fields(fields)
        except FieldError as exc:
            raise BusinessHttpError(f"字段校验失败: {exc}") from exc
        return self._request("POST", "/demo/field-updates", write=True, json_body={
            "task_id": task_id, "business_version": business_version, "unit_key": unit_key,
            "fields": fields, "idempotency_key": idempotency_key})

    def save_stage(self, task, stage, value):
        return self._request('POST', '/demo/stages/' + stage, write=True,
                             json_body={**task, 'value': value})

    def lookup_receipt(self, key: str) -> dict | None:
        data = self.http_get(f'/demo/receipts/{key}')
        if data == {'status': 'absent'}:
            return None
        if isinstance(data, dict) and data.get('status') == 'committed':
            receipt = data.get('receipt')
            if isinstance(receipt, dict) and receipt.get('receipt_id') == key:
                return receipt
        raise BusinessHttpError('回执状态不明或标识不符')

    def read_form(self, task_id: str, *, business_version: str) -> dict:
        return self._request("GET", f"/demo/tasks/{task_id}/form")

    def submit_verified(self, *, task_id, business_version, unit_key, fields, idempotency_key):
        def check():
            receipt = self.lookup_receipt(idempotency_key)
            form = self.read_form(task_id, business_version=business_version)
            for record in [form] + ([] if receipt is None else [receipt]):
                if record.get('task_id') != task_id or record.get('business_version') != business_version:
                    raise BusinessHttpError('任务身份不符')
            return verify_unit(receipt, form.get('groups', {}).get('analyst_results'),
                               idempotency_key, unit_key, fields)

        if check():
            return 'reused'
        try:
            self.write_analysis(task_id=task_id, business_version=business_version, unit_key=unit_key,
                                fields=fields, idempotency_key=idempotency_key)
        except BusinessHttpError:
            if check():
                return 'recovered'
            raise
        if not check():
            raise BusinessHttpError('提交后无回执')
        return 'verified'

    def verify_write(self, *, task_id: str, business_version: str, unit_key: str,
                     expected_fields: dict) -> bool:
        form = self.read_form(task_id, business_version=business_version)
        results = form.get("groups", {}).get("analyst_results", {})
        return results.get(unit_key) == expected_fields
