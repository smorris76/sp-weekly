"""Small strict validator for the explicitly supported JSON Schema subset we ship."""
import json
from pathlib import Path

from .sources import SourceError

ROOT = Path(__file__).resolve().parent.parent


def validate(value, schema, path='$'):
    types = {'object': dict, 'array': list, 'string': str, 'boolean': bool,
             'integer': int, 'null': type(None)}
    kind = schema.get('type')
    if kind not in types:
        raise SourceError('unsupported schema type at ' + path)
    if not isinstance(value, types[kind]) or (kind == 'integer' and isinstance(value, bool)):
        raise SourceError('schema type mismatch at ' + path)
    if 'enum' in schema and value not in schema['enum']:
        raise SourceError('schema enum mismatch at ' + path)
    if kind == 'object':
        fields = schema['properties']
        if set(schema.get('required', [])) - value.keys():
            raise SourceError('schema missing fields at ' + path)
        if schema.get('additionalProperties') is not False:
            raise SourceError('schema must reject additional properties at ' + path)
        if value.keys() - fields.keys():
            raise SourceError('schema extra fields at ' + path)
        for name, item in value.items():
            validate(item, fields[name], path + '.' + name)
    elif kind == 'array':
        if len(value) > schema.get('maxItems', 10000):
            raise SourceError('schema array too long at ' + path)
        for index, item in enumerate(value):
            validate(item, schema['items'], path + '[' + str(index) + ']')
    elif kind == 'string' and not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', 100000):
        raise SourceError('schema string length at ' + path)


def research_schema():
    return json.loads((ROOT / 'research.schema.json').read_text())
