"""Part 3: nobody sees an answer before its question."""
import time
from cluster import wait


def test_causal_order(cluster, nodes):
    a, b, c = nodes
    cluster.cut("node-a", "node-c")
    a.say("question")
    wait(lambda: "question" in b.log(), "question reaches node-b")
    b.say("answer")
    time.sleep(3)
    assert "answer" not in c.log(), "node-c must hold the answer back: it has not seen the question"
    cluster.heal()
    wait(lambda: "answer" in c.log(), "both messages reach node-c")
    log = c.log()
    assert log.index("question") < log.index("answer")
