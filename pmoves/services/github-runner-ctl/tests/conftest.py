'''Load the flat modules of github-runner-ctl by file path, under private names.

The service lays its modules out flat (app.py, metrics.py, nats_publisher.py,
github/), so a plain ``import app`` resolves to whichever of the thirty-odd
app.py files in this repo pytest imported first. The merge-gate ratchet
(pmoves/tools/pytest_ratchet.py) runs EVERY test_*.py in ONE pytest session
with --import-mode=importlib, so that collision is routine, not hypothetical.

Each module is executed from its file under a private name. The modules import
each other by bare name (``from metrics import ...``, ``from github.client
import ...``), so for the duration of one load the private modules are also
published under those bare names and withdrawn again afterwards. Nothing is
left in sys.modules for the next service's tests to trip over.
'''

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SERVICE_DIR = Path(__file__).resolve().parents[1]

#: private module name -> file, in dependency order.
_MODULES = (
    ('_ghrc_metrics', 'metrics.py'),
    ('_ghrc_nats_publisher', 'nats_publisher.py'),
    ('_ghrc_github_models', 'github/models.py'),
    ('_ghrc_github_client', 'github/client.py'),
    ('_ghrc_app', 'app.py'),
)

#: private name -> the bare name the sibling files import it by.
_BARE = {
    '_ghrc_metrics': 'metrics',
    '_ghrc_nats_publisher': 'nats_publisher',
}


def _execute(private, filename):
    '''Run one module file under its private name and return it.'''
    spec = importlib.util.spec_from_file_location(private, SERVICE_DIR / filename)
    assert spec and spec.loader, 'cannot load ' + filename
    module = importlib.util.module_from_spec(spec)
    sys.modules[private] = module

    aliases = {}
    for name, bare in _BARE.items():
        if name in sys.modules:
            aliases[bare] = sys.modules[name]
    if private in ('_ghrc_github_client', '_ghrc_app'):
        package = ModuleType('github')
        package.__path__ = [str(SERVICE_DIR / 'github')]
        package.models = sys.modules['_ghrc_github_models']
        package.client = sys.modules['_ghrc_github_client']
        aliases['github'] = package
        aliases['github.client'] = package.client
        aliases['github.models'] = package.models

    saved = {name: sys.modules[name] for name in aliases if name in sys.modules}
    try:
        sys.modules.update(aliases)
        spec.loader.exec_module(module)
    finally:
        for name in aliases:
            if name in saved:
                sys.modules[name] = saved[name]
            else:
                sys.modules.pop(name, None)
    return module


@pytest.fixture(scope='session')
def ghrc():
    '''The service modules, keyed by bare name.'''
    for private, filename in _MODULES:
        if private not in sys.modules:
            _execute(private, filename)
    return {
        'metrics': sys.modules['_ghrc_metrics'],
        'nats_publisher': sys.modules['_ghrc_nats_publisher'],
        'models': sys.modules['_ghrc_github_models'],
        'client': sys.modules['_ghrc_github_client'],
        'app': sys.modules['_ghrc_app'],
    }
