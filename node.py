import os
import json
import time
import uuid
import threading
import http.client
from queue import Queue
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NODE_ID = os.environ["NODE_ID"]
PEERS = os.environ.get("PEERS", "").split(",")
clock = 0
vc = {}
store = {}
write_counters = {}
seen = {}
pending = {}
messages = []
received = set()
lock = threading.Lock()
queues = {peer: Queue() for peer in PEERS if peer}

balance = 1000
snapshots = {}
transfer_ids = set()
peer_names = {p.split(":")[0]: p for p in queues}

def start_snapshot(sid):
    snapshots[sid] = {"balance": balance, "open": set(peer_names), "in_flight": {n: [] for n in peer_names}}
    for queue in queues.values():
        queue.put({"_path": "/marker", "id": sid, "from": NODE_ID})

def send_worker(peer, queue):
    while True:
        message = queue.get()
        while True:
            connection = None
            try:
                connection = http.client.HTTPConnection(peer, timeout=2)
                connection.request("POST", message.get("_path", "/receive"), json.dumps(message),
                                   {"Content-Type": "application/json"})
                response = connection.getresponse()
                response.read()
                if response.status == 200:
                    break
            except Exception:
                pass
            finally:
                if connection:
                    connection.close()
            time.sleep(0.3)
        queue.task_done()

for peer, queue in queues.items():
    threading.Thread(target=send_worker, args=(peer, queue), daemon=True).start()

def deliver_pending():
    global clock
    while True:
        for mid, message in list(pending.items()):
            if all(seen.get(k, 0) >= v for k, v in message["seen"].items()):
                clock = max(clock, message["lamport"]) + 1
                vc.update({k: max(vc.get(k, 0), v) for k, v in message["vc"].items()})
                vc[NODE_ID] = vc.get(NODE_ID, 0) + 1
                received.add(mid)
                messages.append(message)
                sender = message["from"]
                seen[sender] = seen.get(sender, 0) + 1
                del pending[mid]
                break
        else:
            return

def before(a, b):
    keys = a.keys() | b.keys()
    return all(a.get(k, 0) <= b.get(k, 0) for k in keys) and any(a.get(k, 0) < b.get(k, 0) for k in keys)

def merge_version(key, version):
    current = store.get(key, [])
    if any(v["vc"] == version["vc"] or before(version["vc"], v["vc"]) for v in current):
        return
    store[key] = [v for v in current if not before(v["vc"], version["vc"])] + [version]

class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        size = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(size))

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, {"status": "ok"})
        elif self.path == "/balance":
            with lock:
                result = balance
            self.reply(200, {"balance": result})
        elif self.path.startswith("/snapshot/"):
            sid = self.path[10:]
            with lock:
                snap = snapshots.get(sid)
                result = None if snap is None else {"done": not snap["open"], "balance": snap["balance"], "in_flight": {k: list(v) for k, v in snap["in_flight"].items()}}
            self.reply(404 if result is None else 200, result or {"error": "not found"})
        elif self.path.startswith("/kv/"):
            key = self.path[4:]
            with lock:
                versions = list(store.get(key, []))
            self.reply(200, {"versions": versions})
        elif self.path == "/log":
            with lock:
                result = list(messages)
            self.reply(200, {"messages": result})
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        global clock, balance
        if self.path == "/say":
            data = self.read_body()
            with lock:
                clock += 1
                vc[NODE_ID] = vc.get(NODE_ID, 0) + 1
                message = {"id": str(uuid.uuid4()), "text": data["text"],
                           "from": NODE_ID, "lamport": clock, "vc": dict(vc), "seen": dict(seen)}
                messages.append(message)
                seen[NODE_ID] = seen.get(NODE_ID, 0) + 1
                received.add(message["id"])
                for queue in queues.values():
                    queue.put(message)
                deliver_pending()
            self.reply(200, {"status": "sent"})
        elif self.path == "/transfer":
            data = self.read_body()
            with lock:
                balance -= data["amount"]
                queues[peer_names[data["to"]]].put({"_path": "/money", "id": str(uuid.uuid4()), "from": NODE_ID, "amount": data["amount"]})
            self.reply(200, {"status": "ok"})
        elif self.path == "/money":
            data = self.read_body()
            with lock:
                if data["id"] not in transfer_ids:
                    transfer_ids.add(data["id"])
                    balance += data["amount"]
                    for snap in snapshots.values():
                        if data["from"] in snap["open"]:
                            snap["in_flight"][data["from"]].append(data["amount"])
            self.reply(200, {"status": "ok"})
        elif self.path == "/snapshot":
            sid = str(uuid.uuid4())
            with lock:
                start_snapshot(sid)
            self.reply(200, {"id": sid})
        elif self.path == "/marker":
            data = self.read_body()
            with lock:
                if data["id"] not in snapshots:
                    start_snapshot(data["id"])
                snapshots[data["id"]]["open"].discard(data["from"])
            self.reply(200, {"status": "ok"})
        elif self.path == "/replicate":
            data = self.read_body()
            with lock:
                merge_version(data["key"], data["version"])
            self.reply(200, {"status": "ok"})
        elif self.path == "/receive":
            message = self.read_body()
            with lock:
                if message["id"] not in received:
                    pending.setdefault(message["id"], message)
                    deliver_pending()
            self.reply(200, {"status": "received"})
        else:
            self.reply(404, {"error": "not found"})

    def do_PUT(self):
        if not self.path.startswith("/kv/"):
            self.reply(404, {"error": "not found"})
            return
        key = self.path[4:]
        data = self.read_body()
        with lock:
            context = dict(data.get("context", {}))
            counter = max(write_counters.get(key, 0), context.get(NODE_ID, 0)) + 1
            write_counters[key] = counter
            context[NODE_ID] = counter
            version = {"value": data["value"], "vc": context}
            merge_version(key, version)
            for queue in queues.values():
                queue.put({"_path": "/replicate", "key": key, "version": version})
        self.reply(200, {"status": "ok"})

    def log_message(self, *args):
        pass

ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
