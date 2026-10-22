"""A small fixed allowlist: no commands or paths supplied by templates."""

import os
import platform
import subprocess


def _sysctl(key):
    return subprocess.run(["/usr/sbin/sysctl", "-n", key], capture_output=True, text=True,
                          check=True, timeout=3).stdout.strip()


def hardware():
    system = platform.system()
    results = {
        "os": {"value": f"{system} {platform.mac_ver()[0] if system == 'Darwin' else platform.release()}", "source": "Python platform: OS and release only"},
        "arch": {"value": platform.machine(), "source": "Python platform.machine"},
    }
    if system == "Darwin":
        for key, syskey in (("cpu", "machdep.cpu.brand_string"), ("memory_gib", "hw.memsize")):
            try:
                value = _sysctl(syskey)
                results[key] = {"value": round(int(value) / 1024**3, 3) if key == "memory_gib" else value,
                                "source": f"macOS sysctl {syskey}"}
            except (OSError, ValueError, subprocess.SubprocessError):
                results[key] = {"error": "The fixed macOS hardware query failed."}
    else:
        # The first release supports live collection on macOS. Other systems can use reported facts.
        for key in ("cpu", "memory_gib"):
            results[key] = {"error": "Automatic CPU/RAM collection currently supports macOS only; use a user-reported observation."}
    return results
