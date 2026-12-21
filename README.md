# Lab 2: Logical Clocks

Three servers chat with each other and store the same data. Their wall clocks cannot be trusted and the
network between them breaks. You write the server, and you use **logical clocks** to keep everything in the
right order.

```mermaid
sequenceDiagram
    participant A as node-a
    participant B as node-b
    participant C as node-c
    A->>B: "who wants pizza?" vc = {a:1}
    Note over A,C: network between a and c is broken
    B->>C: "me!" vc = {a:1, b:2}
    Note over C: b had seen a message that c does not have, so wait
    A->>C: "who wants pizza?" (after the repair)
    Note over C: now show both, question first
```

You write **one program**. The tests start three copies of it as node-a, node-b and node-c, send requests, cut
the network between the copies and check the answers.

You build two kinds of logical clocks:

| Clock | What it is | What it tells you |
|---|---|---|
| **Lamport clock** (Part 1) | one number per message | an answer always has a larger number than its question |
| **Vector clock** (Parts 2 and 4) | one counter per node, e.g. `{"node-a": 2, "node-b": 1}` | whether two events are ordered or happened independently (concurrent) |

In general, clocks count **every event** on a node. In this lab there are two kinds of events: **sending** and **receiving** a
chat message. Sending one message to both other nodes is one event. A duplicate that you ignore is not an event.

Good explanation, with the same algorithms as here: [Kleppmann, Distributed Systems](https://www.cl.cam.ac.uk/teaching/2122/ConcDisSys/dist-sys-notes.pdf),
sections on logical time and broadcast, or his [video](https://www.youtube.com/watch?v=x-D8iFU1d-o).

## Start

1. Click **Fork** on this page. In your fork, open the **Actions** tab and enable workflows.
2. Clone **your fork**, not the original (Windows: inside WSL Ubuntu, with Docker Desktop running):

```bash
git clone https://github.com/YOUR-NAME/cdc-lab2.git
cd cdc-lab2
```

3. Write a `Dockerfile` that runs `node.py`.
4. Run the tests for Part 1. They fail, because the server does nothing yet:

```bash
sudo apt install python3-venv     # Ubuntu / WSL only, once
./test.sh -k part1
```

Then do the parts in order. For each part: write the code, run its test, then save and upload your work:

```bash
git add .
git commit -m "Part 1: Lamport clock"
git push
```

First time with git on this computer? Do this once. GitHub does not accept your password in the terminal, so log in with
the [GitHub CLI](https://cli.github.com):

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"     # visible in your public commits
gh auth login                                         # choose GitHub.com, HTTPS, login with a browser
```

`./test.sh` without options runs everything. GitHub runs the same tests after every push: a green check mark next to
your commit means that all tests passed, a red cross means that something failed (click it to see what).

`node.py` already contains an empty HTTP server. You may use another language if you prefer.

Every copy gets two environment variables: `NODE_ID` (`node-a`) and `PEERS` (`node-b:8000,node-c:8000`). The tests
only use the requests below, on port 8000, with JSON. How your nodes talk **to each other** is your decision: HTTP,
gRPC or your `rpc_lib.py` from Lab 1. Keep all data in memory.

## Part 1: Chat with Lamport clocks

| Request | Body | Answer |
|---|---|---|
| `GET /health` | | status 200 when the node is ready |
| `POST /say` | `{"text": "hi"}` | any JSON |
| `GET /log` | | `{"messages": [{"text": "hi", "from": "node-a", "lamport": 1}]}` in the order this node received them |

- `/say` adds the message to this node's log, answers the client **immediately**, and sends it to the other nodes in the background.
- If a node cannot be reached, keep trying. Every message must arrive exactly once.
- Lamport clock: sending a message adds 1. Receiving one sets the clock to `max(own, received) + 1`.

Test: `./test.sh -k part1`

## Part 2: Vector clocks

Add a vector clock `"vc"` to every message in `/log`: the clock of the sender at the moment it sent the message.

- Sending adds 1 to the node's **own** counter. The message carries a copy of the whole clock.
- Receiving takes the maximum of every counter, then adds 1 to the node's **own** counter.

```
node-a sends "pizza?"     {a:1}
node-b receives it        {a:1, b:1}
node-b sends "me!"        {a:1, b:2}
node-a receives it        {a:2, b:2}
```

Clock X is *before* Y if every counter in X is less than or equal to the one in Y, and they are not equal. If neither is before
the other, the messages are *concurrent*: neither sender knew about the other message.

Test: `./test.sh -k part2`

## Part 3: Causal order

The situation in the picture above: never show an answer before its question.

The vector clock counts all events, so it cannot tell you **which message** is missing. Send one more thing with every message:
`seen`, how many messages from each node the sender had in its log, for example `{"node-a": 1}`.

When a message arrives, compare `seen` with your own log:

- You have at least as many messages from every node: show it.
- You have fewer from some node: something is missing. Keep the message aside and check it again after every message you show.

A message counts as received (both clocks) when you show it, not while it waits.

Test: `./test.sh -k part3`

## Part 4: Replicated store

Every node keeps a full copy of a key-value store. Every stored version has its own vector clock.
This one counts only **writes** to that key: a copy of a version keeps the same clock on every node.

| Request | Body | Answer |
|---|---|---|
| `GET /kv/<key>` | | `{"versions": [{"value": "milk", "vc": {"node-a": 1}}]}`, or an empty list |
| `PUT /kv/<key>` | `{"value": "milk,eggs", "context": {"node-a": 1}}` | any JSON |

`context` is the clock of the version the client has read, or `{}` if it has read nothing.

- Clock of the new version: take `context` and raise this node's own counter. Never use the same counter twice for a key.
- Keep a version unless another one is *after* it. Two concurrent versions are a **conflict**: keep and return both, on every node.
- Known limit: if two clients write to the **same node** with the same old context, the second write replaces the first. One counter
  per node cannot tell them apart. The tests do not check this case.
- Write locally, answer the client in under 1 second, replicate in the background. This must also work while the node is cut off.

Example, a shopping cart during a network failure:

| Step | Every node returns |
|---|---|
| node-a writes `milk` | `milk` {a:1} |
| network breaks, node-a writes `milk,bread`, node-c writes `milk,tea` | node-a and node-c differ |
| network is repaired | **both**: `milk,bread` {a:2} and `milk,tea` {a:1, c:1} |
| a client merges them: `milk,bread,tea` with context {a:2, c:1} | one version again |

Amazon built its shopping cart this way: [Dynamo paper](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf), section 4.4.

Test: `./test.sh -k part4`

## Part 5: Chaos

Nothing new to build. The test sends random messages and writes while it breaks and repairs the network. At the end nothing may be
lost, doubled or in the wrong order. A failed run prints its `SEED`: repeat it with `SEED=123 ./test.sh -k part5`.

## Part 6: Snapshot (pairs: required, solo: +5 bonus)

Every node has a bank account with 1000. Implement the Chandy-Lamport snapshot: the recorded balances plus the money in flight are
always exactly 3000. One partner writes this part in a pull request, the other reviews and merges it.

| Request | Body | Answer |
|---|---|---|
| `GET /balance` | | `{"balance": 1000}` |
| `POST /transfer` | `{"to": "node-b", "amount": 5}` | any JSON; the money leaves at once and is added when the message arrives |
| `POST /snapshot` | | `{"id": "..."}` immediately, without waiting for the result |
| `GET /snapshot/<id>` | | what **this** node recorded: `{"done": true, "balance": 900, "in_flight": {"node-b": [5, 12], "node-c": []}}`; status 404 if it does not know the id yet |

Test: `./test.sh -k part6` (skipped until `GET /balance` works)

## Part 7: Publish

1. The job `publish` in `.github/workflows/ci.yml` is already written: when the tests pass on branch `main`, it pushes your
   image to `ghcr.io/<your GitHub name>/cdc-lab2:<full commit SHA>` (all lowercase). Push once and check that it ran.
2. Make the package public: your GitHub profile, **Packages**, `cdc-lab2`, **Package settings**, **Change visibility**.
   Check it: `docker logout ghcr.io`, then `docker pull` your image.
3. Fill in [NOTES.md](NOTES.md): half a page, no screenshots.

## Submit

Paste the link to your fork into the LMS, one per student or pair. We take your last commit before the deadline, pull the image you
published for it and run the original tests on it.

| | Solo | Pair |
|---|---|---|
| Part 1: Chat with Lamport clocks | 10 | 8 |
| Part 2: Vector clocks | 5 | 4 |
| Part 3: Causal order | 5 | 5 |
| Part 4: Replicated store | 20 | 15 |
| Part 5: Chaos | 10 | 8 |
| Part 6: Snapshot | +5 bonus | 10 |
| Part 7: image public 4, tests pass on GitHub 6, NOTES.md 10 | 20 | 20 |
| Defense: a small change in your own code, and questions about it | 30 | 30 |
| **Total** | **100** | **100** |

## Problems

| Problem | Fix |
|---|---|
| `GET /health must answer 200` | Your container crashed or does not listen on `0.0.0.0:8000`. Its output is printed above the error. |
| A test fails only after a `cut` | Connections to a cut node hang. Set a timeout of about 1 second and send from a background thread. |
| No tests run on GitHub | Enable workflows in the **Actions** tab of your fork. |
| `Permission denied` or `403` on push | You cloned the original. Run `git remote set-url origin https://github.com/YOUR-NAME/cdc-lab2.git`, then push again. |
| `refusing to allow ... workflow` on push | Log in again with `gh auth login` (HTTPS), or push with an SSH key. |
| `python3-venv` / `ensurepip` error | `sudo apt install python3-venv`, delete the folder `.venv`, run again. |
