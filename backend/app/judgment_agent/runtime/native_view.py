"""Read-only projection of frozen nodes and recorded Agno results."""
import re

from judgment_agent.agents.factory import describe_mounts
from judgment_agent.observability.redact import redact


def safe(value):
    if isinstance(value, str):
        if re.search(r'(?i)bearer\s|authorization|api[-_ ]?key|password|secret|access_token|sk-[\w-]{12,}', value):
            return '[REDACTED]'
        return redact(value, 6000)
    if isinstance(value, dict):
        return redact({k: safe(v) for k, v in value.items() if k not in (
            'reasoning_content', 'reasoning_steps', 'reasoning_messages', 'messages', 'credential_ref')}, 6000)
    if isinstance(value, list):
        return [safe(v) for v in value]
    return value


def run_view(definition, run):
    agents = definition['agents']
    records = {x['run_id']: x for x in run.get('step_executor_runs') or [] if x.get('run_id')}
    outputs = {}

    def index(items):
        for item in items or []:
            outputs[item.get('step_name')] = item
            index(item.get('steps'))

    index(run.get('step_results'))
    nodes = []

    def visit(items, depth=0, slot='steps'):
        for item in items:
            name = item['name']
            step = outputs.get(name, {})
            call = records.get(step.get('step_run_id'), {})
            raw = call.get('input')
            role = item.get('agent_id')
            spec = agents.get(role)
            tools = [{k: tool[k] for k in ('tool_name', 'tool_args', 'result', 'tool_call_error') if k in tool}
                     for tool in call.get('tools') or []]
            metrics = call.get('metrics') or {}
            nodes.append({'name': name, 'type': item['type'], 'depth': depth, 'slot': slot, 'role': role,
                          'success': step.get('success', True) if step else None,
                          'input': raw.get('input_content', raw) if isinstance(raw, dict) else raw,
                          'output': call.get('content', step.get('content')), 'tools': tools,
                          'metrics': {k: metrics[k] for k in ('duration', 'input_tokens', 'output_tokens',
                                                             'total_tokens') if k in metrics},
                          'contract': definition['contracts'].get(name, {}),
                          'prompt': spec.get('instructions') if spec else None,
                          'agent': {**describe_mounts(spec), 'version': spec['version']} if spec else None})
            for child in ('steps', 'else_steps', 'choices'):
                visit(item.get(child) or [], depth + 1, child)

    visit(definition['steps'])
    return safe({'nodes': nodes})
