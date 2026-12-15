"""Verify allowlisted output, partial Linux results, and read-only behavior."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "inspect_environment.py"
spec = importlib.util.spec_from_file_location("inspection", SCRIPT)
inspection = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inspection)


def test_linux_report_with_missing_packages_and_unsafe_metadata(monkeypatch, capsys):
    secret = "fake-sensitive-value"
    files = {
        "/etc/os-release": f'ID=ubuntu\nVERSION_ID="24.04"\nPRETTY_NAME={secret}\n',
        "/proc/meminfo": "MemTotal:       8388608 kB\n",
        "/sys/class/dmi/id/product_name": "Google Compute Engine\n",
    }
    monkeypatch.setattr(inspection.sys, "platform", "linux")
    monkeypatch.setattr(inspection, "read_system_file", files.get)
    monkeypatch.setattr(inspection.platform, "machine", lambda: "x86_64")
    monkeypatch.setenv("JUPYTERHUB_USER", secret)
    monkeypatch.setenv("JUPYTERHUB_API_TOKEN", secret)
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/private/" + secret)
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    monkeypatch.setattr(inspection.metadata, "version", lambda name: "1.0.0+" + secret)
    monkeypatch.setattr(inspection.shutil, "which", lambda name: "/private/" + secret)
    assert inspection.main([]) == 0
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    report = json.loads(output.out)
    assert report["os"]["distribution"] == {"id": "ubuntu", "version": "24.04"}
    assert report["hardware"]["memory_total_kib_visible"] == 8388608
    assert report["hardware"]["gce_dmi_marker"] is True
    assert report["jupyter"]["hub_session_marker_present"] is True
    assert report["jupyter"]["active_spawner"] == "requires_admin_confirmation"
    assert all(p["version"] is None for p in report["jupyter"]["packages_in_current_python"].values())


def test_absent_system_files_and_packages_are_partial_results(monkeypatch):
    monkeypatch.setattr(inspection.sys, "platform", "linux")
    monkeypatch.setattr(inspection, "read_system_file", lambda path: None)

    def missing(name):
        raise inspection.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(inspection.metadata, "version", missing)
    report = inspection.collect_report()
    assert report["os"]["distribution"] == {"id": None, "version": None}
    assert report["hardware"]["memory_total_kib_visible"] is None
    assert report["hardware"]["gce_dmi_marker"] is None
    assert report["jupyter"]["packages_in_current_python"]["jupyterhub"]["installed"] is False


def test_unknown_distribution_fields_are_not_echoed(monkeypatch):
    monkeypatch.setattr(inspection, "read_system_file", lambda path: 'ID=private-tenant\nVERSION_ID=secret\n')
    assert inspection.linux_distribution() == {"id": "other", "version": None}


def test_failures_and_invalid_arguments_do_not_echo_values(monkeypatch, capsys):
    def fail():
        raise RuntimeError("fake-sensitive-value")

    monkeypatch.setattr(inspection, "collect_report", fail)
    assert inspection.main([]) == 1
    with pytest.raises(SystemExit) as exc:
        inspection.main(["--token=fake-sensitive-value"])
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert "fake-sensitive-value" not in output.out + output.err
    assert output.out == ""


def test_inspection_blocks_writes_network_and_external_commands():
    # A separate interpreter keeps this process-wide hook out of pytest itself.
    code = f"""
import importlib.util, sys, os
spec = importlib.util.spec_from_file_location('inspection', {str(SCRIPT)!r})
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
def audit(event, args):
    if event == 'open':
        mode, flags = args[1], args[2]
        assert not (isinstance(mode, str) and any(c in mode for c in 'wax+'))
        assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
    assert event not in {{'subprocess.Popen', 'socket.connect', 'socket.bind', 'os.system',
                         'os.mkdir', 'os.remove', 'os.rename', 'os.rmdir', 'os.chmod'}}
sys.addaudithook(audit)
raise SystemExit(m.main([]))
"""
    result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["schema_version"] == 1
    assert result.stderr == ""


def test_standalone_without_site_packages_and_without_created_files(tmp_path):
    secret = "fake-sensitive-value"
    for name in (".env", "credentials.json", "jupyterhub_config.py"):
        (tmp_path / name).write_text(secret, encoding="utf-8")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(SCRIPT)], cwd=tmp_path,
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["scope"] == "current_process_environment_only"
    assert secret not in result.stdout + result.stderr
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
