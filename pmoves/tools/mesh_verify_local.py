"""Verify one Linux checkout offline. This is not node enrollment or a scheduling grant."""

import json
import time
import unittest

from pmoves.services.resource_detector import telemetry

SUITES = ('mesh_preview', 'mesh_telemetry')


def main() -> int:
    """Fail on missing checks, skipped cases, test errors or unavailable host counters."""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in SUITES:
        cases = loader.loadTestsFromName('pmoves.tests.test_' + name)
        if not cases.countTestCases():
            raise SystemExit('Empty suite: ' + name)
        suite.addTests(cases)
    result = unittest.TextTestRunner().run(suite)
    if not result.wasSuccessful() or result.skipped or result.expectedFailures:
        return 1
    try:
        counters = telemetry.validated(telemetry.sample(), int(time.time()), 60)
    except (AttributeError, KeyError, OSError, ValueError):
        counters = None
    if counters is None:
        raise SystemExit('Local verification incomplete: fresh Linux host counters required')
    print(json.dumps({'local_verification': 'passed', 'tests': result.testsRun,
                      'observed': counters, 'live_verified': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
