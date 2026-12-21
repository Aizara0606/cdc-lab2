import pytest
from cluster import Cluster


@pytest.fixture(scope="module")
def _cluster():
    c = Cluster()
    yield c
    c.stop()


@pytest.fixture
def cluster(_cluster):
    """A running cluster. The network is repaired before and after every test."""
    _cluster.heal()
    yield _cluster
    _cluster.heal()


@pytest.fixture
def nodes(cluster):
    """a, b, c = nodes"""
    return list(cluster.nodes.values())
