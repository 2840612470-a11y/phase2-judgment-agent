import pytest
from judgment_agent.validators.contracts import ContractError, validate_node_output
from judgment_agent.validators.mapping import FieldError, check_write_fields


def test_contract_accepts_json_string_and_normalizes_types():
    out = validate_node_output("classification", '{"related": true, "confidence": 95}')
    assert out["related"] is True and out["confidence"] == 95


@pytest.mark.parametrize("raw", [
    '{"related": "yes", "confidence": 95}',
    '{"related": true, "confidence": 101}',
    '{"related": true, "confidence": 95, "extra": 1}',
    "not json",
])
def test_contract_rejects_invalid(raw):
    with pytest.raises(ContractError):
        validate_node_output("classification", raw)


def test_write_fields_whitelist():
    check_write_fields({"topic_no": 1, "summary": "ok", "indicator_value": 2380})
    with pytest.raises(FieldError):
        check_write_fields({"topic_no": 1, "drop_table": "x"})
    with pytest.raises(FieldError):
        check_write_fields({"summary": 2380})
    with pytest.raises(FieldError):
        check_write_fields({"topic_no": True})
