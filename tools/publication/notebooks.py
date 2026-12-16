"""Execute only the public notebooks, one new socket-free IPython kernel per process.

Default mode compares every saved result to a clean execution. Use --write only
when intentionally rebuilding approved outputs after editing a notebook.
"""

from __future__ import annotations

import argparse
import base64
import os
import subprocess
import sys
from pathlib import Path

import nbformat as nb
from ipykernel.inprocess.manager import InProcessKernelManager

ROOT = Path(__file__).resolve().parents[2]
NOTES = ROOT / "notebooks"


def execute(path, write=False):
    if path.resolve().parent != NOTES or path.is_symlink():
        raise ValueError("Use publication notebooks only")
    book = nb.read(path, as_version=4)
    nb.validate(book)
    kernel = InProcessKernelManager()
    kernel.start_kernel()
    client = kernel.client()
    client.start_channels()
    number = 0
    images = {f.read_bytes() for f in (ROOT / "results/publication").glob("*.png")}
    shown = 0
    os.chdir(NOTES)
    try:
        for cell in book.cells:
            if cell.cell_type != "code":
                continue
            number += 1
            saved = cell.outputs
            generated = []
            message = client.execute(cell.source, store_history=True, allow_stdin=False)
            reply = client.get_shell_msg(timeout=90)
            if reply["parent_header"]["msg_id"] != message or reply["content"]["status"] != "ok":
                detail = reply["content"].get("evalue", "Unexpected kernel message")
                raise RuntimeError(f"{path.name} cell {number}: {detail}")
            if reply["content"]["execution_count"] != number:
                raise ValueError("Unexpected execution order")
            while True:
                event = client.get_iopub_msg(timeout=90)
                # InProcessKernel attaches no parent header to synchronous stdout.
                standalone = event["msg_type"] == "stream" and not event["parent_header"]
                if not standalone and event["parent_header"].get("msg_id") != message:
                    raise ValueError("Unexpected cross-cell message")
                kind = event["msg_type"]
                body = event["content"]
                if kind == "status" and body["execution_state"] == "idle":
                    break
                if kind in {"status", "execute_input"}:
                    continue
                if kind == "stream" and body["name"] == "stdout":
                    if generated and generated[-1].output_type == "stream":
                        generated[-1].text += body["text"]
                    else:
                        generated.append(
                            nb.v4.new_output("stream", name="stdout", text=body["text"])
                        )
                elif kind == "display_data" and set(body["data"]) == {"image/png", "text/plain"}:
                    raw = base64.b64decode(body["data"]["image/png"])
                    if raw not in images:
                        raise ValueError("Unapproved notebook figure")
                    shown += 1
                    generated.append(
                        nb.v4.new_output(
                            "display_data", data=body["data"], metadata=body["metadata"]
                        )
                    )
                else:
                    raise RuntimeError(f"{path.name} cell {number}: unexpected output {kind}")
            if not write and (saved != generated or cell.execution_count != number):
                raise ValueError(f"Stale output in {path.name} cell {number}")
            cell.outputs = generated
            cell.execution_count = number
    finally:
        client.stop_channels()
        kernel.shutdown_kernel()
    if shown != 1 or number < 3:
        raise ValueError("Unexpected notebook composition")
    nb.validate(book)
    if write:
        nb.write(book, path)
    print(f"{path.name}: {number} cells executed, {shown} approved figure")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--book", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    paths = sorted(NOTES.glob("*.ipynb"))
    if len(paths) != 4:
        raise ValueError("Expected four publication notebooks")
    if args.book:
        if args.book not in paths:
            raise ValueError("Unknown notebook")
        execute(args.book, args.write)
        return
    for path in paths:
        command = [sys.executable, "-B", str(Path(__file__).resolve()), "--book", str(path)]
        env = {**os.environ, "PYDEVD_DISABLE_FILE_VALIDATION": "1", "PYTHONHASHSEED": "42"}
        subprocess.run(
            command + (["--write"] if args.write else []),
            check=True,
            cwd=ROOT,
            env=env,
            timeout=180,
        )


if __name__ == "__main__":
    main()
