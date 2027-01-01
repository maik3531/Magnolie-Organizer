"""One process deadline, two independent stream readers. No shell or communicate()."""
import datetime
import json
import os
import subprocess
import threading
import time


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def save(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    tmp.replace(path)


def observe(folder, argv, cwd, *, env=None, timeout=600, drain=10):
    folder.mkdir()
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
    start = time.monotonic()
    record = dict(argv=list(map(str, argv)), cwd=str(cwd), pid=proc.pid, started=utc(),
                  outerExit=None, exitObserved=None, timedOut=False, deadlineSeconds=timeout)
    evidence = folder / "process.json"

    def read(name, pipe, state):
        try:
            with pipe, (folder / name).open("xb", buffering=0) as out:
                while data := pipe.read(65536):
                    if out.write(data) != len(data):
                        raise OSError("short log write")
                state["eof"] = utc()
                os.fsync(out.fileno())
            state["closed"] = utc()
        except OSError as exc:
            state["error"] = str(exc)

    readers = []
    for name in ("stdout", "stderr"):
        state = record[name] = dict(eof=None, closed=None, error=None)
        thread = threading.Thread(target=read, args=(name, getattr(proc, name), state), daemon=True)
        thread.start()
        readers.append(thread)
    try:
        save(evidence, record)
        record["outerExit"] = proc.wait(timeout=max(0, timeout - (time.monotonic() - start)))
        record["exitObserved"] = utc()
    except subprocess.TimeoutExpired:
        record["timedOut"] = True
        record["deadlineReached"] = utc()
        # A forced exit never supplies a successful outer exit. Only our own process.
        proc.kill()
        try:
            record["cleanupExit"] = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            record["cleanupExit"] = None
    finally:
        record["waitSeconds"] = time.monotonic() - start
        save(evidence, record)
        limit = time.monotonic() + drain
        for thread in readers:
            thread.join(max(0, limit - time.monotonic()))
        # Freeze the decision even if an inherited handle closes later.
        for name, thread in zip(("stdout", "stderr"), readers):
            record[name] = dict(record[name], pending=thread.is_alive())
        save(evidence, record)
    return record


def finished(record):
    return (not record["timedOut"] and record["outerExit"] is not None
            and record["exitObserved"] and all(
                s["eof"] and s["closed"] and not s["pending"] and not s["error"]
                for s in (record["stdout"], record["stderr"])))
