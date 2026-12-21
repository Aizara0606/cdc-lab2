"""Part 2: vector clocks tell "happened before" from "concurrent"."""
from cluster import wait
from test_part1_lamport import find


def compare(x, y):
    nodes = x.keys() | y.keys()
    x_le_y = all(x.get(n, 0) <= y.get(n, 0) for n in nodes)
    y_le_x = all(y.get(n, 0) <= x.get(n, 0) for n in nodes)
    return {(True, True): "equal", (True, False): "before", (False, True): "after"}.get((x_le_y, y_le_x), "concurrent")


def test_vector_clock(cluster, nodes):
    a, b, c = nodes
    cluster.cut("node-a", "node-c")
    cluster.cut("node-b", "node-c")
    c.say("alone")                              # node-c knows nothing about first and second
    a.say("first")
    wait(lambda: "first" in b.log(), "first reaches node-b")
    b.say("second")                             # node-b has seen first
    cluster.heal()
    for n in nodes:
        wait(lambda: {"alone", "first", "second"} <= set(n.log()), f"all messages reach {n.name}")
        alone, first, second = (find(n, t)["vc"] for t in ("alone", "first", "second"))
        for text, vc, want in (("alone", alone, {"node-c": 1}), ("first", first, {"node-a": 1}),
                               ("second", second, {"node-a": 1, "node-b": 2})):     # receive first, then send
            assert {k: v for k, v in vc.items() if v} == want, f"vc of {text}: sending AND receiving add 1"
        assert compare(first, second) == "before", f"first {first} -> second {second}"
        assert compare(alone, first) == "concurrent", f"alone {alone} || first {first}"
        assert compare(alone, second) == "concurrent", f"alone {alone} || second {second}"
