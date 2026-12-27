# SPDX-License-Identifier: Apache-2.0
"""Where a photo's layers are kept."""

import hashlib


def key(name: str) -> str:
    """A photo's folder: safe whatever the file is called."""
    return hashlib.sha256(name.encode()).hexdigest()[:20]
