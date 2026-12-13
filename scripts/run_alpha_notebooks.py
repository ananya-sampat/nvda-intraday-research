"""Execute just the three aggregate-only alpha notebooks in separate Python processes."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import nbformat

ROOT = Path(__file__).resolve().parents[1]
NBDIR = ROOT / "notebooks/alpha"


def run():
    inputs = sorted(NBDIR.glob("0[1-3]_*.ipynb"))
    if len(inputs) != 3:
        raise ValueError("Expected the three approved alpha notebooks")
    cache = ROOT / "results/alpha/private"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        for src in inputs:
            dst = Path(folder) / src.name
            dst.write_bytes(src.read_bytes())
            env = {**os.environ, "IPYTHONDIR": str(Path(folder) / "ipython")}
            res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/execute_final_notebooks.py"),
                    "--one",
                    str(dst),
                ],
                cwd=ROOT,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                check=True,
            )
            info = json.loads(res.stdout.strip().splitlines()[-1])
            nb = nbformat.read(dst, as_version=4)
            nb.metadata.execution_validation = {
                "backend": "isolated IPython process",
                "inputs": "Public aggregate tables and figures only",
            }
            for cell in nb.cells:
                if cell.cell_type == "code" and (
                    not cell.execution_count or any(o.output_type == "error" for o in cell.outputs)
                ):
                    raise ValueError(f"Failed notebook cell in {src.name}")
            nbformat.validate(nb)
            nbformat.write(nb, dst)
            if dst.read_bytes() != src.read_bytes():
                dst.replace(src)
            print(f"{src.name}   {info['executed_code_cells']} code cells passed")


if __name__ == "__main__":
    run()
