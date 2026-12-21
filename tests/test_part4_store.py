"""Part 4: a replicated store that uses vector clocks to find conflicting writes."""
import time
from cluster import wait


def merged(versions):
    """Context that covers all given versions."""
    context = {}
    for v in versions:
        for node, count in v["vc"].items():
            context[node] = max(count, context.get(node, 0))
    return context


def everywhere(nodes, key, values):
    for n in nodes:
        wait(lambda: n.values(key) == sorted(values), f"{n.name}: {key} == {values}")


def test_store_replicates(nodes):
    a, b, c = nodes
    assert a.get("k1") == []
    a.put("k1", "v")
    assert a.values("k1") == ["v"]
    everywhere(nodes, "k1", ["v"])


def test_store_update_replaces(nodes):
    a, b, c = nodes
    a.put("k2", "milk")
    everywhere(nodes, "k2", ["milk"])
    b.put("k2", "milk,eggs", merged(b.get("k2")))
    everywhere(nodes, "k2", ["milk,eggs"])


def test_store_late_old_version(cluster, nodes):
    a, b, c = nodes
    cluster.cut("node-a", "node-c")
    a.put("k3", "old")
    wait(lambda: b.values("k3") == ["old"], "old reaches node-b")
    b.put("k3", "new", merged(b.get("k3")))
    wait(lambda: c.values("k3") == ["new"], "new reaches node-c")
    cluster.heal()
    time.sleep(3)                               # now "old" arrives at node-c, too late
    everywhere(nodes, "k3", ["new"])


def test_store_conflict_and_merge(cluster, nodes):
    a, b, c = nodes
    a.put("k4", "milk")
    everywhere(nodes, "k4", ["milk"])
    cluster.cut("node-a", "node-c")
    cluster.cut("node-b", "node-c")
    a.put("k4", "milk,bread", merged(a.get("k4")))
    c.put("k4", "milk,tea", merged(c.get("k4")))
    assert c.values("k4") == ["milk,tea"], "a node that is cut off still accepts writes"
    cluster.heal()
    everywhere(nodes, "k4", ["milk,bread", "milk,tea"])
    b.put("k4", "milk,bread,tea", merged(b.get("k4")))
    everywhere(nodes, "k4", ["milk,bread,tea"])


def test_store_unseen_version_is_kept(nodes):
    a, b, c = nodes
    a.put("k5", "from a")
    wait(lambda: b.values("k5") == ["from a"], "replicated")
    b.put("k5", "from b")                       # empty context: this client never read the key
    everywhere(nodes, "k5", ["from a", "from b"])


def test_store_answers_fast_when_cut_off(cluster, nodes):
    cluster.cut("node-a", "node-b")
    cluster.cut("node-a", "node-c")
    start = time.monotonic()
    nodes[0].put("k6", "x")
    assert time.monotonic() - start < 1, "answer the client first, replicate in the background"
