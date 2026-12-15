"""Read-only, allowlisted environment report; Python 3.8+ and stdlib only."""

from __future__ import annotations

import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import argparse
from importlib import metadata, util
import json
import os
from pathlib import Path
import platform
import re
import shutil


PACKAGES = (
    "pip", "jupyterhub", "jupyterlab", "jupyter-server", "ipykernel",
    "jupyter-client", "dockerspawner", "jupyterhub-kubespawner",
    "jupyterhub-systemdspawner", "batchspawner",
)
OS_IDS = {
    "ubuntu", "debian", "rhel", "centos", "rocky", "almalinux", "fedora",
    "alpine", "arch", "amzn", "ol", "sles", "opensuse-leap", "linuxmint",
}
VERSION_PATTERN = re.compile(
    r"[0-9]{1,4}\.[0-9]{1,4}(?:\.[0-9]{1,4})?"
    r"(?:(?:a|b|rc)[0-9]{1,4})?(?:\.post[0-9]{1,4})?(?:\.dev[0-9]{1,4})?"
)


def read_system_file(path: str) -> str | None:
    """Read a bounded system-information file, never return raw read errors."""
    try:
        with Path(path).open(encoding="utf-8") as stream:
            return stream.read(65536)
    except (OSError, UnicodeError):
        return None


def linux_distribution() -> dict:
    text = read_system_file("/etc/os-release")
    values = {}
    for line in (text or "").splitlines():
        key, separator, value = line.partition("=")
        if separator and key in {"ID", "VERSION_ID"}:
            values[key] = value.strip().strip("\"'")
    os_id = values.get("ID")
    version = values.get("VERSION_ID", "")
    return {
        "id": os_id if os_id in OS_IDS else ("other" if os_id else None),
        "version": version if re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,4}){0,3}", version) else None,
    }


def package_info(name: str) -> dict:
    try:
        version = metadata.version(name)
    except metadata.PackageNotFoundError:
        return {"installed": False, "version": None}
    except (OSError, UnicodeError, ValueError):
        return {"installed": None, "version": None}
    # Custom/local version suffixes can contain identifying text; omit them.
    return {"installed": True, "version": version if VERSION_PATTERN.fullmatch(version) else None}


def module_available(name: str) -> bool | None:
    try:
        return util.find_spec(name) is not None
    except (ImportError, ValueError, OSError):
        return None


def collect_report() -> dict:
    system = {"linux": "Linux", "darwin": "macOS", "win32": "Windows"}.get(sys.platform, "other")
    machine = platform.machine().lower()
    architecture = {
        "x86_64": "x86_64", "amd64": "x86_64", "arm64": "arm64",
        "aarch64": "arm64", "armv7l": "armv7", "i386": "x86", "i686": "x86",
    }.get(machine, "other")
    memory_kib = None
    gce_marker = None
    if system == "Linux":
        memory = read_system_file("/proc/meminfo")
        match = re.search(r"^MemTotal:\s+([0-9]+)\s+kB$", memory or "", re.MULTILINE)
        memory_kib = int(match.group(1)) if match else None
        product = read_system_file("/sys/class/dmi/id/product_name")
        gce_marker = product.strip() == "Google Compute Engine" if product else None
    implementation = sys.implementation.name
    return {
        "schema_version": 1,
        "scope": "current_process_environment_only",
        "os": {
            "system": system,
            "distribution": linux_distribution() if system == "Linux" else {"id": None, "version": None},
            "architecture": architecture,
        },
        "hardware": {
            "logical_cpu_count": os.cpu_count(),
            "memory_total_kib_visible": memory_kib,
            "gce_dmi_marker": gce_marker,
        },
        "python": {
            "version": ".".join(str(n) for n in sys.version_info[:3]),
            "implementation": implementation if implementation in {"cpython", "pypy", "graalpy"} else "other",
            "is_312": sys.version_info[:2] == (3, 12),
            "in_venv": sys.prefix != sys.base_prefix,
            "venv_module_available": module_available("venv"),
            "ensurepip_module_available": module_available("ensurepip"),
            "python312_command_on_path": shutil.which("python3.12") is not None,
        },
        "jupyter": {
            "hub_session_marker_present": "JUPYTERHUB_USER" in os.environ,
            "container_marker_present": Path("/.dockerenv").exists() or Path("/run/.containerenv").exists(),
            "packages_in_current_python": {name: package_info(name) for name in PACKAGES},
            "active_spawner": "requires_admin_confirmation",
            "deployment_method": "requires_admin_confirmation",
            "home_persistence": "requires_admin_confirmation",
        },
        "commands_on_path": {
            name: shutil.which(name) is not None for name in ("gcloud", "nvidia-smi", "docker", "kubectl")
        },
    }


class SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "ERROR: unsupported arguments; use --help.\n")


def main(argv: list[str] | None = None) -> int:
    parser = SafeArgumentParser(
        prog="inspect_environment.py",
        description="Read-only local environment report. No network, external commands, or configuration changes.",
    )
    parser.parse_args(argv)
    try:
        report = collect_report()
        payload = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True)
    except Exception:
        # Raw exceptions may include paths, usernames, URLs, or credential values.
        print("ERROR: environment inspection failed; no diagnostic details emitted.", file=sys.stderr)
        return 1
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
