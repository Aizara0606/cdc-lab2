"""Part 6, pairs (solo: bonus): Chandy-Lamport snapshot. Skipped while GET /balance is not implemented."""
import random
import threading
import pytest
from cluster import wait


@pytest.fixture(autouse=True)
def implemented(nodes):
    if nodes[0].request("GET", "/balance")[0] == 404:
        pytest.skip("snapshot not implemented")


def transfer(source, target, amount):
    source.ok("POST", "/transfer", {"to": target.name, "amount": amount})


def collect(nodes, sid):
    """Wait until the snapshot is complete. Returns (sum of balances, money in flight)."""
    def part(n):
        status, answer = n.request("GET", f"/snapshot/{sid}")
        return answer if status == 200 and answer["done"] else None
    for n in nodes:
        wait(lambda: part(n), f"snapshot {sid} done on {n.name}")
    parts = [part(n) for n in nodes]
    return sum(p["balance"] for p in parts), sum(sum(x) for p in parts for x in p["in_flight"].values())


def test_snapshot_money_in_flight(cluster, nodes):
    a, b, c = nodes
    cluster.cut("node-a", "node-b")
    transfer(a, b, 100)                         # cannot arrive yet: the money is in flight
    sid = b.ok("POST", "/snapshot")["id"]
    wait(lambda: c.request("GET", f"/snapshot/{sid}")[0] == 200, "the marker reaches node-c")
    cluster.heal()
    assert collect(nodes, sid) == (2900, 100)


def test_snapshot_while_money_moves(nodes):
    running = True

    def move():
        while running:
            x, y = random.sample(nodes, 2)
            transfer(x, y, random.randint(1, 5))
    thread = threading.Thread(target=move)
    thread.start()
    try:
        for n in nodes:
            balances, in_flight = collect(nodes, n.ok("POST", "/snapshot")["id"])
            assert balances + in_flight == 3000
    finally:
        running = False
        thread.join()
