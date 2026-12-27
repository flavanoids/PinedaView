# SPDX-License-Identifier: Apache-2.0
"""Backfill clip_sources for artist indexes fetched before per-song tracking."""

from __future__ import annotations

import datetime
import logging
import re
import shutil
from pathlib import Path
from typing import Any

from pinedaview.music_videos import INDEX, ArtistIndex

logger = logging.getLogger(__name__)

_CLIP_NUM = re.compile(r"clip-(\d+)\.mp4")


def can_map_contiguous(idx: ArtistIndex) -> bool:
    """Whether clip numbers are exactly 1..3n for n sources in order."""
    n = len(idx.sources)
    if n == 0 or not idx.clips:
        return False
    expected = [f"clip-{i}.mp4" for i in range(1, 3 * n + 1)]
    actual = sorted(
        idx.clips,
        key=lambda c: int(m.group(1)) if (m := _CLIP_NUM.fullmatch(c)) else 0,
    )
    return actual == expected


def backfill_index(idx: ArtistIndex) -> bool:
    """Map clip-(3k+1..3k+3) -> sources[k].id. Returns True if mapped."""
    if not can_map_contiguous(idx):
        return False
    new_map: dict[str, str] = {}
    for k, source in enumerate(idx.sources):
        vid_id = str(source.get("id") or "")
        if not vid_id:
            return False
        for m in (1, 2, 3):
            new_map[f"clip-{3 * k + m}.mp4"] = vid_id
    idx.clip_sources = new_map
    return True


def process_library_folder(
    folder: Path,
    *,
    dry_run: bool = False,
    backup_date: str | None = None,
) -> dict[str, Any]:
    """Inspect and optionally backfill an artist folder.

    Returns dict with keys: slug, status ("mapped", "already_mapped",
    "needs_refetch", "skipped", "error"), reason.
    """
    index_file = folder / INDEX
    if not index_file.is_file():
        return {"slug": folder.name, "status": "skipped", "reason": "no index.json"}

    try:
        idx = ArtistIndex.model_validate_json(index_file.read_text())
    except Exception as exc:
        return {"slug": folder.name, "status": "error", "reason": str(exc)}

    if idx.clip_sources and len(idx.clip_sources) == len(idx.clips):
        return {
            "slug": folder.name,
            "status": "already_mapped",
            "reason": "already has clip_sources",
        }

    if not backfill_index(idx):
        return {
            "slug": folder.name,
            "status": "needs_refetch",
            "reason": f"{len(idx.clips)} clips / {len(idx.sources)} sources not contiguous 1..3n",
        }

    if not dry_run:
        date_str = backup_date or datetime.datetime.now().strftime("%Y%m%d")
        bak_file = folder / f"{INDEX}.bak-{date_str}"
        if not bak_file.exists():
            shutil.copy2(index_file, bak_file)

        tmp_file = folder / f"{INDEX}.tmp"
        tmp_file.write_text(idx.model_dump_json(indent=1))
        tmp_file.replace(index_file)

    return {
        "slug": folder.name,
        "status": "mapped",
        "reason": f"{len(idx.clip_sources)} clips mapped",
    }


def run_backfill(
    hot_dir: Path | None,
    cold_dir: Path | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, list[str]]:
    """Run backfill across hot and cold library roots."""
    results: dict[str, list[str]] = {
        "mapped": [],
        "already_mapped": [],
        "needs_refetch": [],
        "skipped": [],
        "error": [],
    }
    date_str = datetime.datetime.now().strftime("%Y%m%d")

    for root in (hot_dir, cold_dir):
        if root is None or not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            res = process_library_folder(child, dry_run=dry_run, backup_date=date_str)
            status = res["status"]
            results[status].append(f"{res['slug']}: {res['reason']}")

    return results
