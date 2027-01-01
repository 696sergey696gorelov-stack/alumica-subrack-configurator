"""Cross-process lock serializing access to the single SolidWorks COM instance.

COM is STA and SolidWorks is a single desktop application; two agents calling it
at once would corrupt documents. This lock works across local stdio and HTTP
transports and across separate agent processes.
"""

from __future__ import annotations

import contextlib
import os
import sys
import time
from pathlib import Path
from typing import Iterator

from .errors import SkillError


@contextlib.contextmanager
def com_lock(timeout: float = 120.0, poll: float = 0.1, lock_path: Path | None = None) -> Iterator[None]:
    path = lock_path or Path(os.environ.get("SOLIDWORKS_SKILL_LOCK", os.path.join(os.path.expanduser("~"), ".solidworks_skill.lock")))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        acquired = False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError:
                time.sleep(poll)
        if not acquired:
            raise SkillError(
                "COM_BUSY",
                f"Another process holds the SolidWorks lock ({path})",
                "Wait for the running operation to finish, then retry.",
            )
        try:
            yield
        finally:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
