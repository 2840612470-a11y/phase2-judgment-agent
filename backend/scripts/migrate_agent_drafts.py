"""Prepare reviewed development drafts, validate tree order, and pass to the Java transaction owner."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess

from judgment_agent.runtime.demo_api import db_url
from judgment_agent.workflows.event_contract import validate_tree


def build(manifest, flows):
    if len(flows) != len(manifest['drafts']) or {x['code'] for x in flows} != set(manifest['drafts']):
        raise ValueError('流程基线不符')
    for flow in flows:
        spec = manifest['drafts'][flow['code']]
        nodes = deepcopy(flow['original'])
        if flow['base'] != spec['base'] or {n['node_code'] for n in nodes} != set(spec['nodes']):
            raise ValueError('版本或节点基线不符')
        for node in nodes:
            key = node['node_code']
            fields = spec['nodes'][key]
            config = node['config']
            if set(config) - {'binding', 'sources', 'human_review'}:
                raise ValueError('未评审的配置字段')
            config.pop('sources', None)
            if fields:
                source, module, stage, inputs, output = fields
                config['binding'] = dict(source=source, module=module, stage=stage)
                if key in spec.get('stop', []):
                    config['stop'] = True
                node['contract'] = dict(inputs=inputs, output=output)
            else:
                if config:
                    raise ValueError('容器配置不为空')
                node['contract'] = dict(inputs=[])
        validate_tree(nodes)
        flow['nodes'] = nodes
    return dict(agents=manifest['agents'], flows=flows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('backup', type=Path)
    parser.add_argument('digest')
    parser.add_argument('driver', type=Path)
    parser.add_argument('--commit-drafts', action='store_true')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    raw = args.backup.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.digest:
        raise ValueError('备份摘要不符')
    manifest = json.loads(Path(__file__).with_name('agent_draft_manifest.json').read_bytes())
    data = build(manifest, json.loads(raw))
    for flow in data['flows']:
        print(flow['code'], len(flow['nodes']), 'tree validated', flush=True)
    if not args.check_only:
        url = db_url()
        command = ['java', '-Dfile.encoding=UTF-8', '-cp', str(args.driver),
                   str(Path(__file__).with_name('AgentDraftMigration.java'))]
        if args.commit_drafts:
            command.append('--commit-drafts')
        lines = [f'jdbc:postgresql://{url.host}:{url.port}/{url.database}', url.username, url.password,
                 json.dumps(data, ensure_ascii=False, allow_nan=False)]
        if any(not value or '\n' in value or '\r' in value for value in lines):
            raise ValueError('迁移参数无效')
        subprocess.run(command, input=('\n'.join(lines)+'\n').encode(), check=True)
