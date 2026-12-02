"""Relocate WebKit's absolute sandbox helper paths in a private runtime copy."""
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys

from appimage_graphics import select


def configure_ibus(appdir, runtime, env):
    # The handbook and background service can outlive a previous AppRun mount.
    original = env.pop("MAGNOLIE_HOST_IM_CACHE", None)
    if original is not None:
        if original:
            env["GTK_IM_MODULE_FILE"] = original
        else:
            env.pop("GTK_IM_MODULE_FILE", None)
    # Match the bundled Debian GTK3's registry lookup, including user overrides.
    libdir = Path("/usr/lib/x86_64-linux-gnu")
    if "GTK_EXE_PREFIX" in env:
        libdir = Path(env["GTK_EXE_PREFIX"]) / "lib"
    default = libdir / "gtk-3.0/3.0.0/immodules.cache"
    source = Path(env.get("GTK_IM_MODULE_FILE", default))
    try:
        registry = source.read_bytes() if source.is_file() else b""
    except OSError:
        registry = b""

    # The fixed-format private path also works with quotes, backslashes and
    # spaces in an extracted AppDir. Keep the host's context IDs and locales.
    module = runtime / "im-ibus.so"
    header = b'"' + os.fsencode(module) + b'"'
    module_line = br'(?m)^([ \t]*)"(?:(?:[^"\\\r\n]|\\.)*/)?im-ibus\.so"(?=[ \t]*(?:#.*)?\r?$)'
    registry, count = re.subn(module_line, lambda match: match[1] + header, registry)
    if not count:
        if "GTK_IM_MODULE_FILE" in env:
            return  # Respect custom registries that intentionally omit IBus.
        # Allow a desktop or GTK_IM_MODULE to request IBus on a host without
        # its GTK client. Empty default locales preserve GTK's auto-selection.
        registry += b'\n\n' + header + b'\n"ibus" "IBus" "ibus" "" ""\n'
    module.symlink_to(appdir / "usr/lib/im-ibus.so")
    cache = runtime / "immodules.cache"
    cache.write_bytes(registry)
    env["MAGNOLIE_HOST_IM_CACHE"] = env.get("GTK_IM_MODULE_FILE", "")
    env["GTK_IM_MODULE_FILE"] = str(cache)


def sandbox_helper(env, bundled):
    policy = Path('/proc/sys/kernel/apparmor_restrict_unprivileged_userns')
    if not policy.exists() or policy.read_text().strip() != '1':
        return bundled
    # Ubuntu authorizes the distro executable's AppArmor path, not a relocated
    # copy. Verify it in the actual library environment; never relax the policy.
    native = Path('/usr/bin/bwrap')
    try:
        subprocess.run([str(native), '--unshare-user', '--unshare-pid',
                        '--ro-bind', '/', '/', '--proc', '/proc', '/bin/true'],
                       env=env, check=True, capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError('The system bubblewrap cannot provide the required AppArmor-approved sandbox') from error
    return native


def relocate(data, old, new):
    old, new = os.fsencode(old), os.fsencode(new)
    if len(new) > len(old) or old + b"\0" not in data:
        raise RuntimeError(f"Unsupported WebKit helper path: {os.fsdecode(old)}")
    return data.replace(old + b"\0", new.ljust(len(old), b"\0") + b"\0")


def launch(appdir, args):
    # Informational CLI modes never create a WebView. Do not load Mesa/WebKit
    # twice or copy its library before printing help/version on headless hosts.
    if args and args[0] in {str(appdir / "usr/bin/magnolie-organizer"),
                            str(appdir / "usr/lib/magnolie-handbuch/magnolie-handbuch")} and any(
            arg in {"--help", "--hilfe", "-h", "--version", "-V"} for arg in args[1:]):
        os.execv(str(appdir / "usr/bin/python3"), [str(appdir / "usr/bin/python3"), *args])
    env = dict(os.environ)
    webkit_api = env.get("MAGNOLIE_WEBKIT_API", "4.1")
    if webkit_api not in {"4.0", "4.1"}:
        raise RuntimeError("Unsupported bundled WebKit API")
    env["LD_PRELOAD"] = select(appdir)
    env["WEBKIT_FORCE_SANDBOX"] = "1"
    env.pop("WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS", None)
    # The shortest compiled path is /usr/bin/bwrap (14 bytes). Exclusive mkdir
    # and 0700 protect the randomly named directory, including against symlinks.
    for attempt in range(128):
        runtime = Path("/tmp") / secrets.token_hex(3)
        try:
            runtime.mkdir(mode=0o700)
            break
        except FileExistsError:
            continue
    else:
        raise RuntimeError("Cannot allocate private WebKit runtime")
    try:
        configure_ibus(appdir, runtime, env)
        # The proxy's namespace binds the helper file, not the application's
        # usr/bin. A symlink works accidentally under /tmp but breaks elsewhere.
        shutil.copy2(appdir / "usr/bin/bwrap", runtime / "b")
        shutil.copy2(appdir / "usr/bin/xdg-dbus-proxy", runtime / "p")
        bwrap = sandbox_helper(env, runtime / 'b')
        (runtime / "w").symlink_to(appdir / f"usr/lib/webkit2gtk-{webkit_api}", target_is_directory=True)
        soname = "libwebkit2gtk-4.0.so.37" if webkit_api == "4.0" else "libwebkit2gtk-4.1.so.0"
        library = appdir / "usr/lib" / soname
        data = library.read_bytes()
        for old, new in ((f"/proc/self/cwd//./usr/lib/webkit2gtk-{webkit_api}", runtime / "w"),
                         ("/usr/bin/bwrap", bwrap),
                         ("/usr/bin/xdg-dbus-proxy", runtime / "p")):
            data = relocate(data, old, new)
        (runtime / library.name).write_bytes(data)
        # WebKit read-only binds LD_LIBRARY_PATH into its sandbox. Include only
        # the packaged data directory so its fontconfig/fonts remain readable.
        env["LD_LIBRARY_PATH"] = f"{runtime}:{appdir}/usr/share:" + env["LD_LIBRARY_PATH"]
        child = subprocess.Popen([str(appdir / "usr/bin/python3"), *args], env=env)
        def forward(signum, frame):
            child.send_signal(signum)
        previous = {sig: signal.signal(sig, forward) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        try:
            return child.wait()
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    finally:
        shutil.rmtree(runtime)


if __name__ == "__main__":
    try:
        code = launch(Path(sys.argv[1]).resolve(), sys.argv[2:])
        sys.exit(code if code >= 0 else 128 - code)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Magnolie AppImage runtime: {error}", file=sys.stderr)
        sys.exit(1)
