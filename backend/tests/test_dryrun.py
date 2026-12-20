from judgment_agent.runtime.dryrun import DryRunSink


class FakeBusiness:
    write_requests = 0

    def read_event(self, event_id):
        return {"event_id": event_id, "title": "玉米到港量减少"}

    def read_baseline(self, *, task_id, event_id, business_version):
        return {"event_id": event_id, "split_limit": 3, "indicators": [{"code": "C51"}]}

    def read_form(self, task_id, *, business_version):
        raise AssertionError("dry-run 不应读取未建任务表单")

    def create_task(self, **kwargs):
        raise AssertionError("dry-run 不得调用业务写")

    def write_analysis(self, **kwargs):
        raise AssertionError("dry-run 不得调用业务写")


def test_dryrun_no_business_writes_and_isolated(db):
    inner = FakeBusiness()
    sink = DryRunSink(inner, db, tenant_id="demo", run_id="run-a")
    task = sink.create_task(event_id="EVT-CORN-001", business_version="v1")
    assert task["persisted"] is False and task["task_id"].startswith("dry-run-a-")
    sink.write_analysis(task_id=task["task_id"], business_version="v1", unit_key="v1:1:data_1",
                        fields={"topic_no": 1, "summary": "ok"}, idempotency_key="k-1")
    form = sink.read_form(task["task_id"], business_version="v1")
    assert form["groups"]["analyst_results"]["v1:1:data_1"]["summary"] == "ok"
    assert form["persisted"] is False
    other = DryRunSink(inner, db, tenant_id="demo", run_id="run-b")
    assert other.read_form(task["task_id"],
                           business_version="v1")["groups"]["analyst_results"] == {}
    assert inner.write_requests == 0
