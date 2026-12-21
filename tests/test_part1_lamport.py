"""Part 1: every node gets every message once, and messages carry a Lamport clock."""
import time
from cluster import wait


def find(node, text):
    return next(m for m in node.ok("GET", "/log")["messages"] if m["text"] == text)


def test_message_reaches_everyone(nodes):
    nodes[0].say("hi")
    assert "hi" in nodes[0].log(), "a node shows its own message immediately"
    for n in nodes:
        wait(lambda: "hi" in n.log(), f"'hi' in the log of {n.name}")


def test_message_survives_partition(cluster, nodes):
    a, b, c = nodes
    cluster.cut("node-a", "node-c")
    a.say("are you there?")
    time.sleep(3)
    cluster.heal()
    wait(lambda: "are you there?" in c.log(), "a message sent during a partition arrives after it")
    time.sleep(2)
    assert c.log().count("are you there?") == 1, "exactly once"


def test_lamport_clock(nodes):
    a, b, c = nodes
    for text in ("a1", "a2", "a3"):
        a.say(text)
    wait(lambda: "a3" in b.log(), "a3 reaches node-b")
    b.say("b1")                                 # node-b has seen a3, so b1 needs a larger number
    wait(lambda: "b1" in c.log() and "a3" in c.log(), "a3 and b1 reach node-c")
    c.say("c1")
    times = []
    for text in ("a1", "a2", "a3", "b1", "c1"):
        for n in nodes:
            wait(lambda: text in n.log(), f"{text} reaches {n.name}")
        same = {find(n, text)["lamport"] for n in nodes}
        assert len(same) == 1, f"all nodes show the same Lamport time for {text}, got {same}"
        times += same
    assert times == sorted(set(times)), f"a1, a2, a3, b1, c1 must have growing Lamport times, got {times}"
