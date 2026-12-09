"""Install the separate, research-only launch agent on Michael's Mac."""

import argparse
import importlib
import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from . import runner

LABEL = "com.blackmountain.email-research"


def install(source_file=None, overture=True):
    if sys.platform != "darwin":
        raise ValueError("This research schedule is for macOS.")
    if not runner.AUTH.is_file():
        raise ValueError("Connect the existing CRM owner worker before installing nightly research.")
    if not overture and not source_file:
        raise ValueError("Choose an initial source file or enable Overture.")
    if overture:
        for module in ("pyarrow.fs", "pyarrow.parquet"):
            importlib.import_module(module)
    os.umask(0o077)
    root = Path(__file__).resolve().parent.parent
    runner.DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    runner.SETTINGS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    cfg = dict(enabled=True, overture=overture)
    if source_file:
        # Persist only public discovery hints; contact emails and phone numbers are
        # re-evaluated on the contractor's own site on every new research record.
        rows = json.loads(Path(source_file).read_text())
        if not isinstance(rows, list):
            raise ValueError("Use a list of public contractor website records.")
        db = runner.connect(runner.DATA / "research.sqlite3")
        try:
            runner.seed_rows(db, rows)
            db.commit()
            saved = [
                dict(json.loads(r["seed"]), priority=r["priority"])
                for r in db.execute("SELECT seed,priority FROM sites")
            ]
        finally:
            db.close()
        if not saved:
            raise ValueError("No candidate websites had a company, city and U.S. state.")
        stable = runner.DATA / "source-websites.json"
        stable.write_text(json.dumps(saved, ensure_ascii=False))
        cfg["sources_file"] = str(stable)
    runner.SETTINGS.write_text(json.dumps(cfg, indent=2) + "\n")
    launch = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    job = dict(
        Label=LABEL,
        ProgramArguments=[sys.executable, "-m", "email_research_worker.runner"],
        WorkingDirectory=str(root),
        RunAtLoad=True,
        StartCalendarInterval=[dict(Minute=m) for m in (0, 15, 30, 45)],
        ProcessType="Background",
        LowPriorityIO=True,
        EnvironmentVariables={"PYTHONDONTWRITEBYTECODE": "1"},
        StandardOutPath=str(runner.DATA / "status.log"),
        StandardErrorPath=str(runner.DATA / "errors.log"),
    )
    content = plistlib.dumps(job)
    domain = "gui/" + str(os.getuid())
    loaded = subprocess.run(["/bin/launchctl", "print", domain + "/" + LABEL], capture_output=True).returncode == 0
    if loaded and launch.exists() and launch.read_bytes() != content:
        raise ValueError("The installed schedule differs. Finish its current run before replacing it.")
    if not launch.exists() or launch.read_bytes() != content:
        launch.write_bytes(content)
    if not loaded:
        subprocess.run(["/bin/launchctl", "bootstrap", domain, str(launch)], check=True)
    return launch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources-file", type=Path)
    parser.add_argument("--no-overture", action="store_true")
    args = parser.parse_args()
    print(install(args.sources_file, not args.no_overture))
