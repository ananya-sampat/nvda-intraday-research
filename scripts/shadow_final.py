"""Operator-only final evidence verification and fixed statistical evaluation."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.umask(0o077)
from ai_hft.shadow.scoring import analyze

if __name__ == "__main__":
    print(json.dumps(analyze(), indent=2, allow_nan=False))
