"""Trusted Agno callbacks for the corn integration; no imports from configuration."""
from dataclasses import replace

from agno.workflow import HumanReview, StepOutput
from pydantic import BaseModel

from judgment_agent.validators.contracts import validate_node_output
from judgment_agent.workflows import rules
from judgment_agent.workflows.rules import RuleFailure

REFS = {
    'evaluator': {'is_related', 'needs_revision'},
    'selector': {'select_release'},
    'end_condition': {'revision_finished'},
    'executor_ref': {'release_decision', 'record_decision', 'stop_rejected', 'end_unrelated',
                     'review_gate', 'ensure_task', 'read_baseline', 'collect_reports',
                     'build_assignment_plan', 'dispatch_units', 'assemble_forms', 'finalize_handoff'},
}


def output(data, name, schema=None):
    item = data.get_step_output(name)
    if not item or not item.success:
        raise RuleFailure(f'缺少有效前序结果: {name}')
    raw = item.content
    if isinstance(raw, BaseModel):
        raw = raw.model_dump()
    return validate_node_output(schema, raw) if schema else raw


def review_needed(step_output):
    return step_output.content != {'decision': 'approved'}


def bind_review(workflow, contracts):
    def protect(steps):
        for item in steps:
            if hasattr(item, 'executor'):
                item.human_review = HumanReview(on_error='fail')
            for slot in ('steps', 'else_steps'):
                protect(getattr(item, slot, None) or [])

    protect(workflow.steps)
    for step in workflow.steps:
        if step.name == 'human_confirm':
            policy = contracts[step.name]
            if (policy.get('review_when') != 'needs_human' or policy.get('on_reject') != 'cancel'
                    or policy.get('on_timeout') != 'cancel' or policy.get('require_approved') is not True):
                raise RuleFailure('审核契约不符')
            step.human_review = HumanReview(requires_output_review=review_needed,
                                            on_reject='cancel', on_timeout='cancel', on_error='fail')
    return workflow


def callbacks(ctx, contracts, *, dispatch=None, approval=None):
    def is_related(step_input):
        return output(step_input, 'classify', 'classification')['related']

    def release_decision(step_input):
        params = contracts['release_gate']
        threshold = params.get('threshold')
        if type(threshold) is not int or not 0 <= threshold <= 100:
            raise RuleFailure('放行阈值非法')
        value = output(step_input, 'initial_judge', 'initial_judge')
        current = replace(ctx, outputs={'initial_judge': value})
        return StepOutput(content=rules.release_decision(current, params))

    def select_release(step_input, step_choices):
        decision = output(step_input, 'release_gate')['decision']
        if decision not in ('approved', 'needs_human', 'rejected'):
            raise RuleFailure('未知放行决定')
        matches = [s for s in step_choices if s.name == decision]
        if len(matches) != 1:
            raise RuleFailure('放行分支缺失或重复')
        return matches[0]

    def record_decision(step_input):
        result = output(step_input, 'release_gate')
        if result not in ({'decision': 'approved'}, {'decision': 'needs_human'}):
            raise RuleFailure('非法放行决定')
        return StepOutput(content=result)

    def stop_rejected(step_input):
        return StepOutput(content={'decision': 'rejected'}, stop=True)

    def end_unrelated(step_input):
        return StepOutput(content=rules.end_unrelated(ctx, {}), stop=True)

    def review_gate(step_input):
        result = record_decision(step_input)
        if output(step_input, result.content['decision']) != result.content:
            raise RuleFailure('分支与放行决定不一致')
        return result

    def ensure_task(step_input):
        gate = output(step_input, 'human_confirm')
        if gate != review_gate(step_input).content:
            raise RuleFailure('审核与放行记录不符')
        if gate != {'decision': 'approved'} and (not approval or approval(ctx) is not True):
            raise RuleFailure('未取得审核通过凭证')
        return StepOutput(content=rules.ensure_task(ctx, {}))

    def read_baseline(step_input):
        current = replace(ctx, outputs={**ctx.outputs, 'ensure_task': output(step_input, 'ensure_task')})
        return StepOutput(content=rules.read_baseline(current, {}))

    def collect_reports(step_input):
        reports = ctx.state.get('reports')
        if not reports:
            raise RuleFailure('尚无报到记录，禁止分派')
        return StepOutput(content={'reports': reports})

    def build_assignment_plan(step_input):
        topics = output(step_input, 'split_topics', 'topic_split')
        reports = output(step_input, 'collect_reports')['reports']
        current = replace(ctx, outputs={'split_topics': topics}, state={**ctx.state, 'reports': reports})
        plan = rules.build_assignment_plan(current, {})
        if len({u['unit_key'] for u in plan['units']}) != len(plan['units']):
            raise RuleFailure('重复分析单元')
        return StepOutput(content=plan)

    async def dispatch_units(step_input):
        if dispatch is None:
            raise RuleFailure('分析服务未绑定')
        return await dispatch(step_input)

    def assemble_forms(step_input):
        values = {name: output(step_input, name) for name in ('ensure_task', 'read_baseline', 'plan_assignment')}
        values['split_topics'] = output(step_input, 'split_topics', 'topic_split')
        merged = rules.assemble_forms(replace(ctx, outputs={**ctx.outputs, **values}), {})
        if dispatch is not None and step_input.get_step_output('analyst_units') is not None:
            from judgment_agent.core.snapshot import snapshot_digest

            expected = output(step_input, 'analyst_units').get('field_digests')
            results = merged['form']['analyst_results']
            if expected is not None and {k: snapshot_digest(v) for k, v in results.items()} != expected:
                raise RuleFailure('汇合回读与已核验结果不一致')
        return StepOutput(content=merged)

    def needs_revision(step_input):
        return output(step_input, 'check_card', 'card_check')['decision'] == 'revise'

    def revision_finished(iteration_results):
        if not iteration_results:
            raise RuleFailure('改卡未执行')
        return True  # V3 allows one pass only; finalization checks the latest card.

    def finalize_handoff(step_input):
        name = 'recheck_card' if needs_revision(step_input) else 'check_card'
        card = output(step_input, name, 'card_check')
        result = rules.finalize_handoff(replace(ctx, outputs={name: card}), {})
        source = 'revise_card' if name == 'recheck_card' else 'cross_review'
        judgment = output(step_input, source)
        if not judgment or (isinstance(judgment, str) and not judgment.strip()):
            raise RuleFailure('缺少有效研判内容')
        result['judgment'] = judgment
        return StepOutput(content=result)

    return [is_related, release_decision, select_release, record_decision, stop_rejected, end_unrelated,
            review_gate, ensure_task, read_baseline, collect_reports, build_assignment_plan,
            dispatch_units, assemble_forms, needs_revision, revision_finished, finalize_handoff]
