"""Partition the ordinary pytest collection across independent CI runners."""

import re

import pytest


def _shard(value):
    match = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", value)
    if match:
        index, count = map(int, match.groups())
        if index <= count:
            return index - 1, count
    raise ValueError("Expected INDEX/COUNT with 1 <= INDEX <= COUNT.")


def pytest_addoption(parser):
    parser.addoption("--kavach-test-shard", type=_shard, metavar="INDEX/COUNT",
                     help="Run one-based CI shard INDEX of COUNT.")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    shard = config.getoption("--kavach-test-shard")
    if shard is None:
        return
    index, count = shard

    # Node IDs provide a stable partition even when parametrization order varies
    # between processes. Preserve pytest's original execution order within it.
    ranked = sorted(items, key=lambda item: item.nodeid)
    selected = set(ranked[index::count])
    deselected = [item for item in items if item not in selected]
    items[:] = [item for item in items if item in selected]
    if deselected:
        config.hook.pytest_deselected(items=deselected)
