"""Read Render's Linux memory budget without logging process or tenant details."""
from pathlib import Path

ROOT = Path("/sys/fs/cgroup")


def read_usage(root=ROOT):
    for current, maximum in (
        ("memory.current", "memory.max"),
        ("memory/memory.usage_in_bytes", "memory/memory.limit_in_bytes"),
    ):
        try:
            usage = int((root / current).read_text().strip())
            limit = int((root / maximum).read_text().strip())
        except (OSError, ValueError):
            continue
        if usage >= 0 and 0 < limit < (1 << 60):
            return usage, limit
    return None
