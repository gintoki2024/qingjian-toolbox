"""Discover and launch separately installed desktop applications."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_application(variable: str, executable: str, mac_names: tuple[str, ...]) -> Path | None:
    override = os.environ.get(variable, "").strip().strip('"')
    if override:
        candidate = Path(override).expanduser()
        if sys.platform == "darwin":
            if candidate.suffix.lower() == ".app" and candidate.is_dir():
                return candidate
        elif candidate.suffix.lower() == ".exe" and candidate.is_file():
            return candidate.absolute()

    if sys.platform == "win32":
        found = shutil.which(executable)
        # Windows may implicitly search the working directory before PATH.
        if found and Path(found).is_absolute() and Path(found).is_file():
            return Path(found)
        folder = Path(executable).stem
        for variable, subdir in (
            ("LOCALAPPDATA", "Programs"), ("ProgramFiles", ""), ("LOCALAPPDATA", ""),
        ):
            root = os.environ.get(variable)
            if root and Path(root).is_absolute():
                candidate = Path(root) / subdir / folder / executable
                if candidate.is_file():
                    return candidate
    elif sys.platform == "darwin":
        for root in (Path("/Applications"), Path.home() / "Applications"):
            for name in mac_names:
                candidate = root / name
                if candidate.is_dir():
                    return candidate
    return None


def launch_application(path: Path, *args: str, environment: dict[str, str] | None = None) -> None:
    env = {**os.environ, **environment} if environment else None
    if sys.platform == "darwin":
        # Launch Services activates an existing instance by default.
        command = ["/usr/bin/open", str(path)]
        for name, value in (environment or {}).items():
            command.extend(["--env", f"{name}={value}"])
        if args:
            command.extend(["--args", *args])
        result = subprocess.run(command, env=env, capture_output=True, text=True)
        if result.returncode:
            raise OSError(result.stderr.strip() or f"macOS 无法打开{path.stem}。")
    elif sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([str(path), *args], env=env, close_fds=True, creationflags=flags)
    else:
        raise OSError("此应用支持 Windows 和 macOS。")
