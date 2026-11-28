# One-shot supervisor for the proposed #395 run

This helper is preparation only. **No product long run has been started by its
author. Root must explicitly prepare the real configuration and start it.** It
does not install a service, schedule work, restart children, or claim a product
acceptance result. Scratch survival for thirty days is not guaranteed.

## Interface

```text
python /absolute/path/run_supervisor.py run /absolute/path/config.json
python /absolute/path/run_supervisor.py inspect /absolute/path/output-directory
```

`run` remains in the foreground. Launch/lifetime management of this single
supervisor belongs to root. Keep one stable script location: its adjacent
`active-run.lock` protects runs started through that location. Do not copy the
script elsewhere to bypass the lock.

Configuration is a JSON object with these required keys:

| Key | Meaning |
| --- | --- |
| `argv` | Nonempty string array; the executable must be an absolute path. No shell is used. |
| `cwd` | Existing absolute working directory. |
| `env_delta` | Explicit nonsecret environment additions/overrides; `null` removes a variable. |
| `output_dir` | New absolute result directory; its parent must exist. Existing directories are refused. |
| `source_sha` | Exact source revision digest, 40 or 64 hexadecimal characters. |
| `patch_sha` | Exact proposed patch digest, 40 or 64 hexadecimal characters. |
| `timeout_seconds` | Positive finite watchdog duration, including supervisor startup. |

Optional `heartbeat_seconds` defaults to 10, and `grace_seconds` defaults to 5
(maximum 60). Digests are supplied provenance labels, not independently verified
file content. Root must calculate/verify them against the actual source and patch.
Do not put credentials into arguments or environment values. The child inherits
only ordinary runtime environment variables listed in `BASE_ENV`; add required
native-runtime paths such as `LD_LIBRARY_PATH`, `GI_TYPELIB_PATH` or
`WEBKIT_DISABLE_DMABUF_RENDERER` explicitly through `env_delta`. Environment values
are not copied into `state.json`. Credential-like variable names are rejected.

## Evidence and limits

The new directory contains atomically replaced, fsynced `state.json`, plus
direct-to-file `stdout.log` and `stderr.log`. Logs are never accumulated in memory.
They can grow on disk; root must choose an appropriate probe logging interval and
provide enough storage. Status includes UTC and monotonic timestamps, a hashed
machine identity, hostname, Linux boot ID, and supervisor/child PID start ticks.

The inspector reports `running` only when host, boot, both process identities and
a recent heartbeat match. Missing/malformed state or another host produces
`unknown`; changed boot or a missing/reused process produces `interrupted`.
Terminal states report the recorded **process** outcome, never thirty-day product
acceptance. Root must also evaluate the probe's actual data, duration and gaps.
A configured thirty-day timeout does not prove thirty days of useful work.

SIGINT, SIGTERM, SIGHUP and timeout trigger SIGTERM, then SIGKILL if necessary,
only for the supervisor's created child process group/session. Unrelated groups
are untouched. Children that deliberately create a separate session escape that
group and are outside this helper's cleanup scope. SIGKILL of the supervisor or
host loss cannot run cleanup; inspection detects the missing supervisor. A live
orphan, unknown previous run, or previous run without a recorded terminal state
blocks further starts. No automatic resume or restart is attempted.

Exit codes: `0` child exit zero; `1` child failure; `124` watchdog timeout;
`128 + signal` handled supervisor signal; `2` refusal or supervisor/start failure.

## Short validation only

Run `python -m unittest -v test_supervisor.py` in this directory. Tests use isolated
copies and short artificial Python children, never the Magnolie product. They
cover normal/failed/start-failed exits, log separation, bounded environment,
output reuse rejection, duplicate/incomplete-run rejection, timeout and descendant
cleanup with an unrelated surviving process, SIGINT/SIGTERM/SIGHUP, a killed
supervisor with orphan detection, and stale/PID/host/boot/malformed state.
