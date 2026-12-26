#!/usr/bin/env python3
"""Run the diagnostic alarm contract probe in a fresh, disposable Thunderbird copy.

No download, installation, user profile discovery or account connection occurs.
Supply a previously verified extracted Linux Thunderbird runtime directory.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path, help="Extracted Thunderbird directory")
    parser.add_argument("--output", required=True, type=Path, help="New scratch directory; must not exist")
    parser.add_argument("--expected-version", default="158.0.1")
    parser.add_argument("--timeout", default=45, type=int)
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    repository = source.parents[1]
    runtime = args.runtime.resolve(strict=True)
    output = args.output.resolve()
    if not (runtime / "thunderbird").is_file() or not (runtime / "omni.ja").is_file():
        parser.error("--runtime must contain thunderbird and omni.ja")
    if output.exists() or output.is_relative_to(repository) or output.is_relative_to(runtime):
        parser.error("--output must be a new scratch directory outside the repository and runtime")
    if args.timeout < 10 or args.timeout > 55:
        parser.error("--timeout must be between 10 and 55 seconds")
    module_names = ["modules/CalAlarmService.sys.mjs", "modules/CalAlarmMonitor.sys.mjs",
                    "modules/calendar/utils/calDataUtils.sys.mjs"]
    with zipfile.ZipFile(runtime / "omni.ja") as archive:
        hashes = {name: hashlib.sha256(archive.read(name)).hexdigest() for name in module_names}
    output.mkdir(parents=True)
    application = output / "application"
    shutil.copytree(runtime, application, symlinks=True)
    # Do not replace any configuration in the supplied runtime.
    pref = application / "defaults/pref/magnolie-alarm-probe.js"
    config = application / "alarm-probe.cfg"
    if pref.exists() or config.exists():
        parser.error("The runtime already contains this probe configuration")
    pref.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "prefs.js", pref)
    shutil.copyfile(source / "alarm-probe.cfg", config)
    profile = output / "profile"
    profile.mkdir()
    command = [str(application / "thunderbird"), "--headless", "--no-remote", "--offline",
               "--profile", str(profile)]
    environment = dict(os.environ, MAGNOLIE_ALARM75_ROOT=str(output), MOZ_HEADLESS="1")
    with (output / "runtime.log").open("w") as log:
        process = subprocess.Popen(command, env=environment, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            exit_code = process.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            print(f"Native probe timed out; inspect {output / 'runtime.log'}", file=sys.stderr)
            return 1
    result_path = output / "result.json"
    if not result_path.exists():
        print(f"Native probe did not produce results (exit {exit_code}); inspect {output}", file=sys.stderr)
        return 1
    result = json.loads(result_path.read_text())
    with zipfile.ZipFile(application / "omni.ja") as archive:
        copied_hashes = {name: hashlib.sha256(archive.read(name)).hexdigest() for name in module_names}
    result["moduleSha256"] = hashes
    result["copiedModulesUnchanged"] = copied_hashes == hashes
    result["processExitCode"] = exit_code
    result["expectedVersion"] = args.expected_version
    result["versionMatched"] = result.get("thunderbirdVersion") == args.expected_version
    result["passed"] = (result.get("passed") is True and result["versionMatched"]
                        and result["copiedModulesUnchanged"] and exit_code == 0)
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"passed": result["passed"], "version": result.get("thunderbirdVersion"),
                      "tests": len(result.get("tests", [])), "result": str(result_path)}, indent=2))
    for row in result.get("tests", []):
        print(("PASS " if row["passed"] else "FAIL ") + row["name"])
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
