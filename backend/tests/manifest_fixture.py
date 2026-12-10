"""Generate ConfigMap-mode test fixtures in a temporary directory, never deploy them.
The fixture namespace is synthetic and no credentials or cluster connection are needed.
"""

import atexit
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_NS = "rg-test"
MANIFEST_ENV = {
    "NAMESPACE",
    "RG_PREFIX",
    "RG_LABEL",
    "RG_BUILT",
    "RG_IMAGE",
    "RG_PG_IMAGE",
    "RG_POSTGREST_IMAGE",
    "RG_AUTH_MODE",
    "RG_IMAGE_PULL_SECRET",
}
_temp = None


def fixture_dir():
    global _temp
    if _temp is None:
        _temp = tempfile.TemporaryDirectory(prefix="rg-manifest-test-")
        atexit.register(_temp.cleanup)
        env = {k: v for k, v in os.environ.items() if k not in MANIFEST_ENV}
        env["NAMESPACE"] = FIXTURE_NS
        env["RG_BUILT"] = "0"
        subprocess.run(
            [sys.executable, str(ROOT / "generate.py"), "--output-dir", _temp.name],
            env=env,
            cwd=_temp.name,
            check=True,
            capture_output=True,
            text=True,
        )
    return Path(_temp.name)
