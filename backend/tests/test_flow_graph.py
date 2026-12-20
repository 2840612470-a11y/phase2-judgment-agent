import copy

import pytest
from judgment_agent.core.flow_graph import FlowGraphError, validate_flow_graph
from judgment_agent.core.seed_data import (
    CONDITION_NAMES,
    RULE_NAMES,
    build_flow_v1_graph,
)

BASE = {
    "entry": "a",
    "nodes": [
        {"id": "a", "type": "FUNCTION", "function": "r1"},
        {"id": "b", "type": "FUNCTION", "function": "r2"},
    ],
    "edges": [{"from": "a", "to": "b"}],
}
KW = {"known_agents": {"clf"}, "known_functions": {"r1", "r2"}, "known_conditions": {"decision"}}


def test_valid_graph():
    validate_flow_graph(BASE, **KW)


def test_seed_flow_v1_is_valid():
    graph = build_flow_v1_graph()
    agents = {"classifier", "graph_analyst", "initial_judge", "topic_splitter",
              "market_analyst", "data_analyst", "cross_analyst", "card_checker"}
    validate_flow_graph(graph, known_agents=agents, known_functions=RULE_NAMES,
                        known_conditions=CONDITION_NAMES)


@pytest.mark.parametrize("mutate", [
    lambda g: g["nodes"].append({"id": "c", "type": "FUNCTION", "function": "nope"}),
    lambda g: g["nodes"].append({"id": "c", "type": "AGENT", "agent": "ghost"}),
    lambda g: g["edges"].append({"from": "a", "to": "b", "condition": {"name": "ghost"}}),
    lambda g: g["edges"].append({"from": "b", "to": "a"}),
    lambda g: g["nodes"].append({"id": "c", "type": "HUMAN"}),
    lambda g: g.__setitem__("entry", "missing"),
    lambda g: (g["nodes"].extend([
        {"id": "c", "type": "FUNCTION", "function": "r1"},
        {"id": "d", "type": "FUNCTION", "function": "r2"},
        {"id": "e", "type": "FUNCTION", "function": "r2"},
    ]), g["edges"].extend([
        {"from": "a", "to": "c"}, {"from": "b", "to": "e"},
        {"from": "c", "to": "d"}, {"from": "e", "to": "d"},
    ])),
])
def test_invalid_graphs_rejected(mutate):
    graph = copy.deepcopy(BASE)
    mutate(graph)
    with pytest.raises(FlowGraphError):
        validate_flow_graph(graph, **KW)
