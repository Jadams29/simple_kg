# tests/workers.py
"""Worker functions for parallel tests; top-level so spawned worker processes can import them."""

import os
import time
from pathlib import Path

from simple_kg.matching import OwnId, RuleSet
from simple_kg.pipeline import FileOutcome, process_file


def slow_worker(path: Path, own: OwnId, rules: RuleSet) -> FileOutcome:
    if "SLOW" in path.name:
        time.sleep(60)
    return process_file(path, own, rules)


def crash_worker(path: Path, own: OwnId, rules: RuleSet) -> FileOutcome:
    if "CRASH" in path.name:
        os._exit(3)
    return process_file(path, own, rules)
