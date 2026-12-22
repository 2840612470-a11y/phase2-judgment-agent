import socket
import threading
import time

import pytest
import uvicorn
from demo.business_service.app import create_app
from judgment_agent.tools.business_http import BusinessHttpClient, BusinessHttpError


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def business(business_engine, monkeypatch):
    monkeypatch.setenv(
        "DEMO_BUSINESS_TOKENS",
        '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')
    port = _free_port()
    config = uvicorn.Config(create_app(business_engine), host="127.0.0.1", port=port,
                            log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


def test_write_then_independent_readback(business):
    client = BusinessHttpClient(business, "tok-demo")
    task = client.create_task(event_id="EVT-CORN-001", business_version="v1")
    fields = {"topic_no": 1, "summary": "到港量下降", "indicator_value": 2380}
    receipt = client.write_analysis(task_id=task["task_id"], business_version="v1",
                                    unit_key="v1:1:data_1", fields=fields,
                                    idempotency_key="idem-1")
    assert receipt["receipt_id"] == "idem-1" and client.write_requests == 1
    assert client.lookup_receipt('idem-1') == receipt
    assert client.lookup_receipt('absent') is None
    assert client.verify_write(task_id=task["task_id"], business_version="v1",
                               unit_key="v1:1:data_1", expected_fields=fields) is True
    wrong = dict(fields, summary="不一致")
    assert client.verify_write(task_id=task["task_id"], business_version="v1",
                               unit_key="v1:1:data_1", expected_fields=wrong) is False


def test_invalid_fields_rejected_before_http(business):
    client = BusinessHttpClient(business, "tok-demo")
    task = client.create_task(event_id="EVT-CORN-001", business_version="v1")
    with pytest.raises(BusinessHttpError):
        client.write_analysis(task_id=task["task_id"], business_version="v1",
                              unit_key="v1:1:data_1", fields={"drop_table": "x"},
                              idempotency_key="idem-2")
    assert client.write_requests == 0


def test_unknown_event_classified_error(business):
    client = BusinessHttpClient(business, "tok-demo")
    with pytest.raises(BusinessHttpError):
        client.read_event("NOPE")
