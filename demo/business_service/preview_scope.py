"""Isolated synthetic service fixture; never used to authorize live jobs."""
STAGES = {
    'event_library': {'event_judge', 'graph_path', 'initial_judge', 'release'},
    'judgment_task': {'baseline', 'split_topics', 'report', 'assignment', 'analysis', 'handoff'},
    'cross_judgment': {'cross_review', 'check_card', 'revise_card', 'finalize_handoff'},
}
SINGLE = {'initial_judge', 'split_topics', 'report', 'cross_review', 'check_card', 'revise_card'}
FUNCTIONS = {'release', 'baseline', 'assignment', 'handoff', 'finalize_handoff'}
PREVIEW_SCOPE = {(m, s): ('function' if s in FUNCTIONS else 'analyst' if s in {'report','analysis'} else 'module_rule')
                 for m, stages in STAGES.items() for s in stages}
