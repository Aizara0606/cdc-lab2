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
seen = {}
pending = {}
messages = []
received = set()
lock = threading.Lock()
queues = {peer: Queue() for peer in PEERS if peer}

def send_worker(peer, queue):
    while True:
        message = queue.get()
        while True:
            connection = None
            try:
                connection = http.client.HTTPConnection(peer, timeout=2)
                connection.request("POST", "/receive", json.dumps(message),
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
        elif self.path == "/log":
            with lock:
                result = list(messages)
            self.reply(200, {"messages": result})
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        global clock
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
        elif self.path == "/receive":
            message = self.read_body()
            with lock:
                if message["id"] not in received:
                    pending.setdefault(message["id"], message)
                    deliver_pending()
            self.reply(200, {"status": "received"})
        else:
            self.reply(404, {"error": "not found"})

    def log_message(self, *args):
        pass

ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
