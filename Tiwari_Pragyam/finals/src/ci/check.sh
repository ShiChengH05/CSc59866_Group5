#!/bin/sh
# The check that .github/workflows/ci.yml runs on every push; it can also be run by hand:  sh ci/check.sh
# Steps: (1) unit tests, (2) input and misuse checks (T7), (3) Docker unavailable (T11), (4) service never healthy (T4),
# (5) one normal run (T1, 1 repetition; the duration-5 run is not part of CI), (6) a late cut is rejected as invalid (T8).
set -eu
cd "$(dirname "$0")/.."
echo "runner version: $(python3 runner/runner.py version)"
python3 -m unittest discover -v tests
TEST_OUT=evidence/ci/run T1_RUNS=1 T1_SKIP_DURATION=1 python3 tests/integration.py T7 T11 T4 T8 T1
