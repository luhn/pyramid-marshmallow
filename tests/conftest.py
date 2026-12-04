import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--run-slow",
        action="store_true",
        help="Run tests marked as slow.",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "slow: slow tests, skipped unless --run-slow is given"
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-slow"):
        return
    skip = pytest.mark.skip(reason="slow test, use --run-slow to run")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)
