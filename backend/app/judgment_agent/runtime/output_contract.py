"""Offline validation of versioned model outputs. No business decisions here."""
import json
import math
import re

from jsonschema import Draft202012Validator


def _local_only(value):
    if isinstance(value, dict):
        if {'$ref', '$dynamicRef', '$recursiveRef'} & value.keys():
            raise ValueError('仅允许内联输出协议')
        for child in value.values():
            _local_only(child)
    elif isinstance(value, list):
        for child in value:
            _local_only(child)


class OutputMismatch(ValueError):
    def __init__(self, errors):
        super().__init__('JSON Schema 校验失败')
        self.errors = errors


class OutputContract:
    def __init__(self, document):
        _local_only(document)
        if not isinstance(document, dict):
            raise ValueError('输出协议必须是对象')
        Draft202012Validator.check_schema(document)
        if (document.get('type') != 'object' or document.get('additionalProperties') is not False
                or not document.get('properties') or document.get('$schema', Draft202012Validator.META_SCHEMA['$id'])
                != Draft202012Validator.META_SCHEMA['$id']):
            raise ValueError('需要封闭的 JSON Schema 2020-12 对象')
        self.document = document
        self.validator = Draft202012Validator(document)

    def errors(self, value):
        errors = {}
        for error in self.validator.iter_errors(value):
            if error.path:
                errors[str(error.path[0])] = error.validator
            elif error.validator == 'required':
                for key in set(self.document['required']) - value.keys():
                    errors[key] = 'required'
            elif error.validator == 'additionalProperties':
                for key in value.keys() - self.document['properties'].keys():
                    errors[key] = 'additionalProperties'
            else:
                errors['$'] = error.validator
        return errors

    def validate(self, value):
        errors = self.errors(value)
        if errors:
            raise OutputMismatch(errors)
        return value


def parse_output(raw, schema):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError('重复输出字段')
        return dict(pairs)

    def number(text):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError('非法 JSON 数字')
        return value

    if not isinstance(raw, str):
        raise ValueError('模型未返回文本')
    fence = re.fullmatch(r'\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*', raw, re.S | re.I)
    obj = json.loads(fence[1] if fence else raw, object_pairs_hook=unique,
                     parse_constant=number, parse_float=number)
    if isinstance(schema, OutputContract):
        return schema.validate(obj)
    return schema.model_validate(obj, strict=True).model_dump(mode='json')
