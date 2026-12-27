# SPDX-License-Identifier: Apache-2.0
"""Rewrite a `uv export` requirements file, in place, for an upgrade-only sync.

Run with the target venv's python. A package already installed there gets
`>=` its locked version (raised, never lowered); a missing one keeps `==`.
yt-dlp is dropped: pineda-update keeps it newer than the lock on purpose.
"""

import importlib.metadata as m
import re
import sys

out = []
for line in open(sys.argv[1]):
    r = re.match(r"([A-Za-z0-9._-]+)==", line)
    if not r or r.group(1).lower() == "yt-dlp":
        continue
    try:
        m.version(r.group(1))
        line = line.replace("==", ">=", 1)
    except m.PackageNotFoundError:
        pass
    out.append(line)
open(sys.argv[1], "w").writelines(out)
