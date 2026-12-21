#!/bin/bash
# Build your image and test it:  ./test.sh            everything
#                                ./test.sh -k part1   only Part 1
set -e
cd "$(dirname "$0")"
docker build -t lab2-node .
[ -x .venv/bin/pytest ] || { python3 -m venv .venv && .venv/bin/pip -q install pytest==8.4.2 pytest-xdist==3.8.0; }
IMAGE=lab2-node .venv/bin/pytest -v -n 3 --dist loadfile tests "$@"
