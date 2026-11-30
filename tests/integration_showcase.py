"""Install and reopen the shipped example on a fresh pinned native profile."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "demo/api")]
import native_launcher as launcher
import features
import project_service
import showcase


def main():
    original_data = launcher.workspace.DATA
    original_home = os.environ.get("DSH_HOME")
    try:
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            launcher.workspace.DATA = root / "data"
            launcher.workspace.DATA.mkdir()
            home = root / "home"
            fixture = showcase.install()
            assert fixture == showcase.install()
            # Let the browser exercise first-run guidance with only the built-in example.
            with launcher.native_services(0, home=home, configured=False, background=False, timeout=30):
                pass
            with launcher.native_services(0, home=home, configured=False, background=False, timeout=30) as (url, _):
                browser = subprocess.run(["node", str(ROOT / "tests/integration_showcase.cjs"), url], timeout=160)
                if browser.returncode:
                    raise RuntimeError(f"Showcase browser check exited with code {browser.returncode}.")
            ordinary = project_service.create_project("隔离检查")
            assert [x["id"] for x in features.list_features(ordinary["id"], ordinary["id"])] == ["chat"]
    finally:
        launcher.workspace.DATA = original_data
        if original_home is None:
            os.environ.pop("DSH_HOME", None)
        else:
            os.environ["DSH_HOME"] = original_home


if __name__ == "__main__":
    main()
