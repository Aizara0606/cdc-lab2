# Notes

Team: Nurakhmet Asimaaigerim, Sarsengaliyeva Aizara

**How to run my image:**

From the updated fork, run:

```bash
IMAGE=ghcr.io/aizara0606/cdc-lab2:$(git rev-parse HEAD)
docker pull --platform linux/amd64 "$IMAGE"
docker run --platform linux/amd64 --rm -p 8000:8000 -e NODE_ID=node-a -e PEERS= "$IMAGE"
```

This starts a single node on port 8000. Run ./test.sh to verify the full three-node system locally.

**One design decision and why:**

We used background FIFO queues for each peer to ensure reliable delivery without blocking client requests. Unique message IDs prevent duplicates, while vector clocks preserve causal relationships and identify conflicting store versions. FIFO channels also support the Chandy-Lamport snapshot algorithm.

**One bug I had, how I found it, and a link to the commit that fixed it:**

During implementation, incorrect indentation caused the Python server to crash inside Docker. The tests reported that the container was not running. We identified the problem using python3 -m py_compile node.py and restored the correct indentation. After the fix, all three Lamport clock tests passed.

Fix: https://github.com/Aizara0606/cdc-lab2/commit/7c6ab69
