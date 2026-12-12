"""CLI entry points must not initialize the gateway or model stack."""
import subprocess
import sys

import pytest


@pytest.mark.parametrize("name", ["client", "connect"])
def test_client_imports_are_lightweight(name):
    code = f"""
import sys
from kavach_prerouter import {name}
assert not {{'kavach_prerouter.security', 'kavach_prerouter.protection', 'onnxruntime', 'fastapi'}} & sys.modules.keys()
"""
    subprocess.run([sys.executable, "-c", code], check=True)
