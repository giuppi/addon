# -*- coding: utf-8 -*-
"""Pytest configuration: headless Kodi stubs and safe sys.path ordering."""

import os
import sys
import tempfile

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LIB_DIR = os.path.join(REPO_ROOT, "lib")

if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
# Append lib/ (never insert at 0) so stdlib modules like reprlib are never shadowed.
if LIB_DIR not in sys.path:
    sys.path.append(LIB_DIR)

from tests.stubs.kodi_stubs import install_kodi_stubs  # noqa: E402

_SESSION_TMP = tempfile.mkdtemp(prefix="s4me_pytest_")
install_kodi_stubs(repo_root=REPO_ROOT, base_tmp_dir=_SESSION_TMP)


@pytest.fixture(autouse=True)
def reset_httptools_circuit_breaker():
    """Ensure circuit breaker state does not leak across tests."""
    yield
    httptools = sys.modules.get("core.httptools")
    if httptools and hasattr(httptools, "reset_circuit_breaker"):
        httptools.reset_circuit_breaker()
