import pytest
from judgment_agent.agents.resource_bindings import freeze_resources


class DB:
    def __init__(self, patch=None):
        self.patch = patch or {}

    def execute(self, sql, args):
        tenant, key, version = args
        assert 'tenant_id' in sql and 'version=%s' in sql and 'max(' not in sql.lower()
        self.row = dict(tenant_id=tenant, id=key, version=version, category_id='c' if key in ('a','b') else None,
                        enabled=True, status='PUBLISHED', module='m', kind='PROMPT',
                        agent_type='ANALYST' if key in ('a','b') else 'GENERAL',
                        persona='role', work_method='method', model_ref='model',
                        config={'instructions': 'task'}, resources=[{'id':'opaque','version':7}])
        if key.startswith('skill'):
            self.row.update(kind='SKILL', config={'key':key, 'digest':'a'*64})
        self.row.update(self.patch)
        return self

    def fetchone(self):
        return self.row


def freeze(stage, patch=None):
    return freeze_resources(DB(patch), stage, tenant='t', category='c', module='m',
                            permitted={'opaque','skill-a','skill-b'}, allowed_agents={'agent'})


def test_agent_and_resource_grants_are_independent():
    stage = {'agent_ref': {'id': 'agent', 'version': 4}}
    for agents, resources in [(set(), {'agent', 'opaque'}), ({'agent'}, set())]:
        with pytest.raises(ValueError, match='未授权'):
            freeze_resources(DB(), stage, tenant='t', category='c', module='m',
                             permitted=resources, allowed_agents=agents)


def test_restore_checks_original_digest_and_current_permissions():
    from judgment_agent.agents.resource_bindings import restore_resources
    stage = {'agent_ref': {'id': 'agent', 'version': 4}}
    frozen = freeze(stage)
    scope = dict(tenant='t', category='c', module='m', permitted={'opaque'}, allowed_agents={'agent'})
    assert restore_resources(DB(), frozen, frozen['digest'], **scope) == frozen
    for patch in ({'persona': 'changed'}, {'config': {'instructions': 'changed'}}, {'enabled': False}):
        with pytest.raises(ValueError):
            restore_resources(DB(patch), frozen, frozen['digest'], **scope)
    with pytest.raises(ValueError):
        restore_resources(DB(), frozen, frozen['digest'], **dict(scope, permitted=set()))
    with pytest.raises(ValueError):
        restore_resources(DB(), frozen, '0' * 64, **scope)
    frozen['resources'][0]['config']['instructions'] = 'tampered'
    with pytest.raises(ValueError):
        restore_resources(DB(), frozen, frozen['digest'], **scope)


REF = {'id':'opaque','version':7}


def test_restore_and_mount_rechecks_skill_package(tmp_path):
    from judgment_agent.agents.resource_bindings import restore_and_mount
    from judgment_agent.skills.resolver import package_digest
    folder = tmp_path / 'skill-a'
    folder.mkdir()
    md = folder / 'SKILL.md'
    md.write_text('---\nname: skill-a\ndescription: Example method\n---\nRead.', encoding='utf8')
    db = DB({'config': {'key': 'skill-a', 'digest': package_digest('skill-a', root=tmp_path)}})
    scope = dict(tenant='t', category='c', module='m', permitted={'skill-a'})
    frozen = freeze_resources(db, {'resources': [{'id': 'skill-a', 'version': 2}]}, **scope)
    def mount(keys):
        return restore_and_mount(db, frozen, frozen['digest'], allowed_skills=keys, root=tmp_path, **scope)
    assert mount({'skill-a'})[1].get_skill_names() == ['skill-a']
    with pytest.raises(ValueError):
        mount(set())
    md.write_text('changed', encoding='utf8')
    with pytest.raises(ValueError):
        mount({'skill-a'})


def test_version_and_skills():
    out = freeze({'resources':[REF, {'id':'skill-a','version':2}, {'id':'skill-b','version':3}]})
    assert [(r['kind'],r['version']) for r in out['resources']] == [('PROMPT',7),('SKILL',2),('SKILL',3)]
    assert freeze({'agent_ref':{'id':'agent','version':4}})['resources'][0]['id']=='opaque'


@pytest.mark.parametrize('stage', [{}, {'resources':[]}, {'resources':[REF,REF]},
    {'resources':[REF], 'agent_ref':REF}, {'resources':[dict(REF,version=True)]},
    {'resources':[dict(REF,id='forbidden')]}])
def test_invalid_reference(stage):
    with pytest.raises(ValueError):freeze(stage)


@pytest.mark.parametrize('patch', [{'tenant_id':'another'},{'version':9},{'id':'other'},
    {'category_id':'other'},{'enabled':False},{'status':'DRAFT'},{'module':'another'},
    {'kind':'UNKNOWN'},{'config':{}}])
def test_invalid_resource(patch):
    with pytest.raises(ValueError):freeze({'resources':[REF]}, patch)
