import json
import subprocess
from pathlib import Path


SCRIPT = Path("deploy-portable.ps1").resolve()


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPT),
            *arguments,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8-sig",
        check=False,
    )


def test_deploy_preserves_data_without_nesting(tmp_path: Path):
    package = tmp_path / "package"
    install = tmp_path / "installed"
    backups = tmp_path / "backups"
    (package / "data").mkdir(parents=True)
    (package / "OutlookSync.exe").write_bytes(b"new-program")
    (package / "data" / "README.txt").write_text("placeholder", encoding="utf-8")
    (install / "data").mkdir(parents=True)
    (install / "OutlookSync.exe").write_bytes(b"old-program")
    (install / "data" / "app.db").write_bytes(b"existing-data")

    result = _run(
        "-PackageRoot", str(package),
        "-InstallRoot", str(install),
        "-BackupRoot", str(backups),
        "-NoStart",
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert (install / "OutlookSync.exe").read_bytes() == b"new-program"
    assert (install / "data" / "app.db").read_bytes() == b"existing-data"
    assert not (install / "data" / "data").exists()
    assert not (install / "data" / "README.txt").exists()
    assert Path(payload["backup_path"], "OutlookSync.exe").read_bytes() == b"old-program"


def test_deploy_what_if_changes_nothing(tmp_path: Path):
    package = tmp_path / "package"
    install = tmp_path / "installed"
    (package / "data").mkdir(parents=True)
    (package / "OutlookSync.exe").write_bytes(b"new-program")
    (install / "data").mkdir(parents=True)
    (install / "OutlookSync.exe").write_bytes(b"old-program")

    result = _run("-PackageRoot", str(package), "-InstallRoot", str(install), "-WhatIf")

    assert result.returncode == 0, result.stderr
    assert (install / "OutlookSync.exe").read_bytes() == b"old-program"
    assert "what_if" in result.stdout.lower()
