ALLOWED_ANALYSIS_FIELDS = frozenset({
    "topic_no", "analyst_id", "summary", "indicator_value", "indicator_unit", "source", "status", "references",
})
FIELD_TYPES = {
    "topic_no": int,
    "analyst_id": str,
    "summary": str,
    "indicator_value": (int, float),
    "indicator_unit": str,
    "source": str,
    "status": str,
    "references": list,
}


class FieldError(ValueError):
    pass


def check_write_fields(fields: dict) -> None:
    if not isinstance(fields, dict) or not fields:
        raise FieldError("字段集不能为空")
    unknown = set(fields) - ALLOWED_ANALYSIS_FIELDS
    if unknown:
        raise FieldError(f"未授权字段: {sorted(unknown)}")
    for name, value in fields.items():
        expected = FIELD_TYPES[name]
        if isinstance(value, bool) or not isinstance(value, expected):
            raise FieldError(f"{name} 类型非法")
