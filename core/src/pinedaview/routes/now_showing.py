# SPDX-License-Identifier: Apache-2.0
"""What the screen reports it is showing, and motion."""

from __future__ import annotations

import logging

from fastapi import (
    APIRouter,
    Request,
    Response,
)

from pinedaview.now_showing import (
    MotionReport,
    MotionSample,
    NowShowingReport,
    ScreenLook,
    ScreenLookReport,
)
from pinedaview.routes.deps import SHOWN, NowShowingView, RuntimeDep, from_display, now_showing_view

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/now-showing")
async def get_now_showing(runtime: RuntimeDep) -> NowShowingView:
    """What the screen last reported showing."""
    return now_showing_view(runtime)


@router.post("/api/now-showing", status_code=204)
async def report_now_showing(
    body: NowShowingReport, request: Request, runtime: RuntimeDep
) -> Response:
    """The screen reports what it is showing."""
    # No broadcast: nothing on screen depends on it, and a photo swap
    # every 20s shouldn't rebuild every screen's view.
    if from_display(runtime, request):
        runtime.now_showing.report(SHOWN, body.card, body.item)
    return Response(status_code=204)


@router.post("/api/now-showing/look", status_code=204)
async def report_look(body: ScreenLookReport, request: Request, runtime: RuntimeDep) -> Response:
    """The screen reports someone looking at it."""
    if from_display(runtime, request):
        runtime.now_showing.report_look(SHOWN, ScreenLook(**body.model_dump()))
    return Response(status_code=204)


@router.post("/api/now-showing/motion", status_code=204)
async def report_motion(body: MotionReport, runtime: RuntimeDep) -> Response:
    """The screen reports motion in front of it."""
    # Kept either way; logged at INFO only when something went wrong, so
    # a healthy screen doesn't write a journal line every minute.
    s = runtime.now_showing.report_motion(body)
    logger.log(
        logging.INFO if s.anomaly else logging.DEBUG,
        "motion %s on %s: %.1f fps over %d frames (%.0f ms), p50 %.1f p95 %.1f worst %.1f ms %s",
        s.what,
        s.device_id[:8],
        s.fps,
        s.frames,
        s.ms,
        s.p50,
        s.p95,
        s.worst,
        s.detail,
    )
    return Response(status_code=204)


@router.get("/api/now-showing/motion")
async def get_motion(runtime: RuntimeDep, device_id: str | None = None) -> list[MotionSample]:
    """When motion was last seen in front of the screen."""
    return runtime.now_showing.motion(device_id)
