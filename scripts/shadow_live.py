"""Local NVDA simulation. Live data and enrollment are separately guarded."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.umask(0o077)

from ai_hft.shadow.common import immutable
from ai_hft.shadow.journal import inspect
from ai_hft.shadow.protocol import (
    ENROLLMENT,
    LIVE,
    STOP,
    check_freeze,
    freeze,
    live,
    live_day,
    load_enrollment,
    register,
    stream_id,
)
from ai_hft.shadow.recovery import recover


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="command", required=True)
    cmds.add_parser("status", help="Offline integrity and enrollment check")
    cmds.add_parser("freeze", help="Write the immutable offline implementation freeze once")
    auth = cmds.add_parser("register", help="Requires explicit approval and independent service")
    auth.add_argument("--approve-sha256", required=True)
    auth.add_argument("--approve-key-sha256", required=True)
    auth.add_argument("--i-approve-enrollment", action="store_true")
    day = cmds.add_parser("stream", help="LIVE DATA requires daily permission and registration")
    day.add_argument("day")
    day.add_argument("--authorize-live-data", action="store_true")
    cmds.add_parser("kill", help="Latch a local stop. No automatic reset.")
    audit = cmds.add_parser("recover", help="Read-only session audit. Does not recreate trades.")
    audit.add_argument("day")
    verification = audit.add_mutually_exclusive_group()
    verification.add_argument("--verify-remote", action="store_true")
    verification.add_argument(
        "--forensic",
        action="store_true",
        help="Local chain only, return exposure even if remote receipts are incomplete",
    )
    args = p.parse_args()
    if args.command == "status":
        result = {
            "implementation": check_freeze(),
            "enrollment_present": ENROLLMENT.is_file(),
            "kill_switch": STOP.exists(),
            "check_type": "offline only",
            "data_requested": False,
            "enrollment_verified": bool(load_enrollment(online=False))
            if ENROLLMENT.is_file()
            else False,
        }
    elif args.command == "freeze":
        result = {"implementation": freeze(), "action": "offline freeze"}
    elif args.command == "register":
        result = {
            "enrollment": register(
                args.approve_sha256, args.approve_key_sha256, args.i_approve_enrollment
            )
        }
    elif args.command == "stream":
        result = {"verified_session_close": live(args.day, authorized=args.authorize_live_data)}
    elif args.command == "kill":
        if not STOP.exists():
            immutable(STOP, str(time.time_ns()).encode())
        result = {"kill_switch": True}
    else:
        body, witness = load_enrollment(online=args.verify_remote)
        live_day(body, args.day)
        path = LIVE / args.day / "ledger.sqlite"
        record = inspect(
            path,
            witness=None if args.forensic else witness,
            stream=stream_id(body, args.day),
            online=args.verify_remote,
            forensic=args.forensic,
        )
        result = recover(path, record)
        result["online_checked"] = args.verify_remote
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
