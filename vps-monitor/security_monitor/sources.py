"""Incremental Linux journal and rotating-file followers."""

from __future__ import annotations

import json
import logging
import os
import selectors
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .config import SourceConfig


logger = logging.getLogger(__name__)
LineSink = Callable[[str, str, float], None]
MAX_LINE_LENGTH = 16_384


def _clean_line(line: str) -> str:
    return line.replace("\x00", "")[:MAX_LINE_LENGTH].rstrip("\r\n")


def _journal_command(config: SourceConfig, cursor_file: Path | None) -> list[str]:
    command = ["journalctl", "--follow", "--no-pager", "--quiet"]
    if cursor_file is not None:
        cursor_file.parent.mkdir(parents=True, exist_ok=True)
        command.extend(("--output=json", f"--cursor-file={cursor_file}"))
        if not cursor_file.exists():
            command.append("--lines=0")
    else:
        command.extend(("--output=cat", "--lines=0"))
    for unit in config.units:
        command.extend(("--unit", unit))
    command.extend(config.matches)
    return command


def _journal_record(raw: str) -> tuple[str, float] | None:
    try:
        record = json.loads(raw)
        if not isinstance(record, dict):
            return None
        message = record.get("MESSAGE")
        if not isinstance(message, str):
            return None
        realtime = record.get("__REALTIME_TIMESTAMP")
        observed_at = float(realtime) / 1_000_000 if realtime is not None else time.time()
        return _clean_line(message), observed_at
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def _follow_journal(
    config: SourceConfig,
    sink: LineSink,
    stop_event: threading.Event,
    cursor_dir: Path | None = None,
) -> None:
    cursor_file = cursor_dir / f"{config.source_id}.journal.cursor" if cursor_dir else None
    command = _journal_command(config, cursor_file)

    while not stop_event.is_set():
        process: subprocess.Popen[str] | None = None
        selector: selectors.BaseSelector | None = None
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            if process.stdout is None:
                raise RuntimeError("journalctl stdout is unavailable")
            selector = selectors.DefaultSelector()
            selector.register(process.stdout, selectors.EVENT_READ)
            logger.info("Journal source %s started", config.source_id)

            while not stop_event.is_set() and process.poll() is None:
                for key, _ in selector.select(timeout=1.0):
                    raw_line = key.fileobj.readline()
                    if not raw_line:
                        continue
                    if cursor_file is None:
                        sink(config.source_id, _clean_line(raw_line), time.time())
                    else:
                        parsed = _journal_record(raw_line)
                        if parsed:
                            sink(config.source_id, parsed[0], parsed[1])
        except FileNotFoundError:
            logger.error("journalctl is not installed")
            stop_event.wait(10)
        except Exception as exc:
            logger.warning("Journal source %s failed: %s", config.source_id, type(exc).__name__)
            stop_event.wait(2)
        finally:
            if selector is not None:
                selector.close()
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()


def _read_file_cursor(path: Path | None) -> tuple[int, int] | None:
    if path is None:
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        inode = int(value["inode"])
        offset = int(value["offset"])
        return inode, offset
    except (FileNotFoundError, OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _write_file_cursor(path: Path | None, inode: int, offset: int) -> None:
    if path is None:
        return
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps({"inode": inode, "offset": offset}, separators=(",", ":")),
            encoding="utf-8",
        )
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _follow_file(
    config: SourceConfig,
    sink: LineSink,
    stop_event: threading.Event,
    cursor_dir: Path | None = None,
) -> None:
    assert config.path is not None
    path = Path(config.path)
    cursor_file = cursor_dir / f"{config.source_id}.file.json" if cursor_dir else None
    restored_cursor = _read_file_cursor(cursor_file)
    first_open = True

    while not stop_event.is_set():
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                identity = os.fstat(handle.fileno()).st_ino
                file_size = os.fstat(handle.fileno()).st_size
                if restored_cursor and restored_cursor[0] == identity and restored_cursor[1] <= file_size:
                    handle.seek(restored_cursor[1])
                elif first_open and config.start_at_end:
                    handle.seek(0, os.SEEK_END)
                first_open = False
                restored_cursor = None
                cursor_dirty = False
                last_cursor_save = time.monotonic()
                logger.info("File source %s following %s", config.source_id, path)

                while not stop_event.is_set():
                    line = handle.readline()
                    if line:
                        sink(config.source_id, _clean_line(line), time.time())
                        cursor_dirty = True
                        if time.monotonic() - last_cursor_save >= 1:
                            _write_file_cursor(cursor_file, identity, handle.tell())
                            cursor_dirty = False
                            last_cursor_save = time.monotonic()
                        continue

                    stop_event.wait(0.5)
                    if cursor_dirty:
                        _write_file_cursor(cursor_file, identity, handle.tell())
                        cursor_dirty = False
                        last_cursor_save = time.monotonic()
                    try:
                        current = path.stat()
                    except FileNotFoundError:
                        break
                    if current.st_ino != identity or current.st_size < handle.tell():
                        break
                if cursor_dirty:
                    _write_file_cursor(cursor_file, identity, handle.tell())
        except FileNotFoundError:
            logger.warning("Source file does not exist yet: %s", path)
            stop_event.wait(30)
        except PermissionError:
            logger.error("Permission denied while reading %s", path)
            stop_event.wait(30)
        except OSError as exc:
            logger.warning("File source %s failed: %s", config.source_id, exc)
            stop_event.wait(2)


def _journal_available(config: SourceConfig) -> bool:
    journalctl = shutil.which("journalctl")
    if not journalctl:
        return False
    command = [journalctl, "--no-pager", "--quiet", "--lines=0"]
    for unit in config.units:
        command.extend(("--unit", unit))
    command.extend(config.matches)
    try:
        return subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _follow_journal_or_file(
    config: SourceConfig,
    sink: LineSink,
    stop_event: threading.Event,
    cursor_dir: Path | None = None,
) -> None:
    if _journal_available(config):
        _follow_journal(config, sink, stop_event, cursor_dir)
        return
    logger.warning("Journal unavailable for %s; using %s", config.source_id, config.path)
    _follow_file(config, sink, stop_event, cursor_dir)


def start_sources(
    configs: tuple[SourceConfig, ...],
    sink: LineSink,
    stop_event: threading.Event,
    *,
    cursor_dir: Path | None = None,
) -> list[threading.Thread]:
    targets = {
        "journal": _follow_journal,
        "file": _follow_file,
        "journal_or_file": _follow_journal_or_file,
    }
    threads: list[threading.Thread] = []
    for config in configs:
        thread = threading.Thread(
            target=targets[config.source_type],
            args=(config, sink, stop_event, cursor_dir),
            name=f"source-{config.source_id}",
            daemon=True,
        )
        thread.start()
        threads.append(thread)
    return threads
