"""Part 5: random writes, messages and partitions. At the end nothing may be lost, doubled or out of order.
Repeat a failed run with the seed it printed:  SEED=123 ./test.sh -k part5"""
import os
import random
from cluster import pairs, wait
from test_part4_store import merged


def test_chaos(cluster, nodes):
    seed = int(os.environ.get("SEED", random.randrange(10**6)))
    print(f"SEED={seed}")
    rnd = random.Random(seed)
    seen_before = {}                            # message -> messages its sender had already delivered
    items = set()

    for i in range(60):
        n = rnd.choice(nodes)
        if i % 8 == 0:
            cluster.heal()
            for pair in rnd.sample(pairs(), rnd.randint(0, 3)):
                cluster.cut(*pair)
        if rnd.random() < 0.5:
            seen_before[f"m{i}"] = n.log()
            n.say(f"m{i}")
        else:                                   # add one item to the shopping cart, as a client would
            versions = n.get("cart")
            cart = {x for v in versions for x in v["value"].split(",")} | {f"i{i}"}
            n.put("cart", ",".join(sorted(cart)), merged(versions))
            items.add(f"i{i}")
    cluster.heal()

    for n in nodes:
        wait(lambda: len(n.log()) >= len(seen_before), f"{n.name} delivers all {len(seen_before)} messages", 40)
        log = n.log()
        assert sorted(log) == sorted(seen_before), f"{n.name}: every message exactly once"
        for text, earlier in seen_before.items():
            for e in earlier:
                assert log.index(e) < log.index(text), f"{n.name}: {e} happened before {text}"

    wait(lambda: nodes[0].values("cart") == nodes[1].values("cart") == nodes[2].values("cart"), "carts are equal", 40)
    found = {x for value in nodes[0].values("cart") for x in value.split(",")}
    assert found == items, f"lost items: {sorted(items - found)}"
    nodes[0].put("cart", "done", merged(nodes[0].get("cart")))
    for n in nodes:
        wait(lambda: n.values("cart") == ["done"], f"{n.name}: the merge replaces all versions")
