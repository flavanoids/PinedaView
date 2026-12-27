# SPDX-License-Identifier: Apache-2.0
"""Raw frames in, a fragmented MP4 out: by the GPU where it can, else x264."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_F_SETPIPE_SZ = 1031
# What the frames are shrunk to. A Pi 4's H.264 decoder stops at 1088 lines:
# past that it says nothing, and leaves rubbish in the rows below.
OUT = (1728, 1080)


def command(
    out: Path, *, device: str | None, size: tuple[int, int], fps: int, mbps: int
) -> list[str]:
    """ffmpeg's arguments. A keyframe (and so a piece the player can start
    from or drop) every two seconds; no B-frames, which the Pi's decoder
    would have to reorder."""
    w, h = size
    to_w, to_h = OUT
    rate = [
        "-b:v",
        f"{mbps}M",
        "-maxrate",
        f"{round(mbps * 1.3)}M",
        "-bufsize",
        f"{mbps * 2}M",
    ]
    # Told to the stream itself: as output options they make ffmpeg convert.
    colour = [
        "-bsf:v",
        "h264_metadata=colour_primaries=1:transfer_characteristics=1"
        ":matrix_coefficients=1:video_full_range_flag=0",
    ]
    head = ["ffmpeg", "-y", "-v", "error"]
    if device:
        head += ["-vaapi_device", device]
    raw = [
        "-f",
        "rawvideo",
        "-pix_fmt",
        "nv12",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
    ]
    if device:
        codec = [
            "-vf",
            f"format=nv12,hwupload,scale_vaapi=w={to_w}:h={to_h}:mode=hq",
            "-c:v",
            "h264_vaapi",
            "-profile:v",
            "high",
            "-rc_mode",
            "VBR",
        ]
    else:
        codec = [
            "-vf",
            f"scale={to_w}:{to_h}:flags=lanczos",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
        ]
    return [
        *head, *raw, *codec, *rate, "-bf", "0", "-level", "4.2",
        "-g", str(fps * 2), "-keyint_min", str(fps * 2),
        *colour, "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", str(out),
    ]  # fmt: skip


class Encoder:
    """`async with Encoder(...) as e: await e.frame(bytes)`; raises on exit
    if ffmpeg failed."""

    def __init__(self, args: list[str]) -> None:
        self._args = args
        self._thread = ThreadPoolExecutor(1)

    async def __aenter__(self) -> Encoder:
        self._p = subprocess.Popen(self._args, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert self._p.stdin
        self._fd = self._p.stdin.fileno()
        with contextlib.suppress(OSError):  # past the user's limit: the default does
            fcntl.fcntl(self._fd, _F_SETPIPE_SZ, 1 << 20)
        return self

    def _write(self, data: memoryview) -> None:
        at = 0
        while at < len(data):
            at += os.write(self._fd, data[at:])

    async def frame(self, data: memoryview) -> None:
        await asyncio.get_running_loop().run_in_executor(self._thread, self._write, data)

    async def __aexit__(self, kind: object, *_: object) -> None:
        def finish() -> tuple[int, str]:
            if kind and self._p.poll() is None:
                self._p.kill()
            _, err = self._p.communicate()
            return self._p.returncode, err.decode(errors="replace")[-400:]

        code, err = await asyncio.get_running_loop().run_in_executor(None, finish)
        self._thread.shutdown()
        # A broken pipe says nothing: what ffmpeg said is the reason.
        if err and (code or kind):
            raise RuntimeError(f"ffmpeg {code}: {err}")
