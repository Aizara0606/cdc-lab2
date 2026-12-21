"""Starts three nodes and breaks the network between them. Do not change this file."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

NODES = ["node-a", "node-b", "node-c"]
TOOLS = "ghcr.io/bakha611/cdc-lab1:v2"          # has the "ip" command; your image does not need it
COMPOSE = Path(__file__).resolve().parent.parent / "compose.yml"


def sh(*cmd, **env):
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **env})
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}{r.stderr}")
    return r.stdout.strip()


class Node:
    def __init__(self, name, url):
        self.name, self.url = name, url

    def request(self, method, path, body=None, timeout=5):
        """Returns (status, JSON body)."""
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data, {"Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, None

    def ok(self, method, path, body=None):
        status, answer = self.request(method, path, body)
        assert status == 200, f"{method} {path} on {self.name}: HTTP {status}"
        return answer

    def say(self, text):
        return self.ok("POST", "/say", {"text": text})

    def log(self):
        return [m["text"] for m in self.ok("GET", "/log")["messages"]]

    def get(self, key):
        return self.ok("GET", f"/kv/{key}")["versions"]

    def put(self, key, value, context=None):
        return self.ok("PUT", f"/kv/{key}", {"value": value, "context": context or {}})

    def values(self, key):
        return sorted(v["value"] for v in self.get(key))


class Cluster:
    """Three containers of $IMAGE, and one helper per node that breaks the node's network."""

    def __init__(self, image=None):
        self.is_cut = False
        self.project = f"lab2-{uuid.uuid4().hex[:8]}"
        self.env = {"IMAGE": image or os.environ.get("IMAGE", "lab2-node"), "PORT_A": "0", "PORT_B": "0", "PORT_C": "0"}
        try:
            self.compose("up", "-d")
            ids = {n: self.compose("ps", "-aq", n) for n in NODES}
            self.ip = {n: sh("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", i)
                       for n, i in ids.items()}
            for n in NODES:
                sh("docker", "run", "-d", "--rm", "--name", f"{self.project}-net-{n}", "--network", f"container:{ids[n]}",
                   "--cap-add", "NET_ADMIN", TOOLS, "sleep", "900")
            self.nodes = {n: Node(n, "http://" + self.compose("port", n, "8000")) for n in NODES}
            wait(self.healthy, "GET /health must answer 200 on all nodes", 20)
        except BaseException:
            print(self.compose("logs", "--tail", "30"))
            self.stop()
            raise

    def compose(self, *args):
        return sh("docker", "compose", "-p", self.project, "-f", str(COMPOSE), *args, **self.env)

    def healthy(self):
        try:
            return all(n.request("GET", "/health", timeout=1)[0] == 200 for n in self.nodes.values())
        except OSError:
            return False

    def on(self, *commands):
        """Run commands (node, command) on several nodes at the same time."""
        with ThreadPoolExecutor() as pool:
            list(pool.map(lambda x: sh("docker", "exec", f"{self.project}-net-{x[0]}", "sh", "-c", x[1]), commands))

    def cut(self, x, y):
        """Network partition between two nodes. Packets vanish silently (they go to a MAC address that
        does not exist), so connections do not fail at once: they hang until your timeout."""
        drop = "ip neigh replace {} lladdr 02:00:00:00:00:01 dev eth0 nud permanent"
        self.on((x, drop.format(self.ip[y])), (y, drop.format(self.ip[x])))
        self.is_cut = True

    def heal(self):
        if self.is_cut:
            self.on(*((n, "ip neigh flush dev eth0 nud permanent") for n in NODES))
            self.is_cut = False

    def stop(self):
        subprocess.run(["docker", "rm", "-f", *(f"{self.project}-net-{n}" for n in NODES)], capture_output=True)
        self.compose("down", "-v", "-t", "0")


def wait(condition, message, seconds=20):
    """Poll until condition() is true."""
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, f"not true after {seconds} s: {message}"
        time.sleep(0.1)


def pairs():
    return list(combinations(NODES, 2))
