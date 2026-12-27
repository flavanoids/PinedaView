# SPDX-License-Identifier: Apache-2.0
"""Health, metrics, system updates, secrets and store ingest."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    Response,
)
from fastapi.responses import (
    PlainTextResponse,
)
from pydantic import BaseModel, Field

from pinedaview import __version__
from pinedaview.observability import health_report, render_metrics
from pinedaview.routes.deps import RuntimeDep, broadcast_view_change
from pinedaview.system import HostStats, local_stats
from pinedaview.updates import (
    UpdateStatus,
    get_update_status,
    run_update,
)
from pinedaview.view import PROTOCOL_VERSION

logger = logging.getLogger(__name__)

router = APIRouter()


class Health(BaseModel):
    """Whether the server and its parts are working."""

    status: str = "ok"
    version: str = PROTOCOL_VERSION
    """The frozen wire-protocol version (see DECISIONS 0009), not the release."""
    app_version: str
    """The running server's release version (SemVer)."""
    providers: list[str]
    subscribers: int
    cards_ready: int
    cards_total: int
    ok: bool = True
    """False when a deep check failed (the database). A degraded server still
    answers 200 on the shallow fields; ``GET /api/health`` returns 503."""
    uptime_s: float = 0.0
    checks: dict[str, str] = Field(default_factory=dict)


class SecretList(BaseModel):
    """The names of the stored secrets."""

    names: list[str]


class SecretValue(BaseModel):
    """A secret's value."""

    value: str


class SystemView(BaseModel):
    """The software version and the host."""

    server: HostStats
    screen: HostStats | None = None
    """The screen's Pi, from its last MQTT report; None until one arrives."""


@router.get("/api/health")
async def health(runtime: RuntimeDep, response: Response) -> Health:
    """Whether the server and its parts are working."""
    report = await health_report(runtime)
    if not report["ok"]:
        response.status_code = 503
    return Health(
        app_version=__version__,
        providers=runtime.scheduler.provider_keys,
        subscribers=runtime.broadcaster.subscriber_count,
        cards_ready=len(runtime.cards.ready_ids()),
        cards_total=len(runtime.cards.all()),
        ok=report["ok"],
        uptime_s=report["uptime_s"],
        checks=report["checks"],
    )


@router.get("/api/metrics", response_class=PlainTextResponse, include_in_schema=False)
async def metrics(runtime: RuntimeDep) -> str:
    """Prometheus metrics."""
    return render_metrics(runtime)


@router.get("/api/secrets")
async def list_secrets(runtime: RuntimeDep) -> SecretList:
    """The names of the stored secrets (never their values)."""
    return SecretList(names=runtime.secrets.names())


@router.put("/api/secrets/{name}", status_code=204)
async def set_secret(name: str, body: SecretValue, runtime: RuntimeDep) -> Response:
    """Store a secret."""
    runtime.secrets.set(name, body.value)
    runtime.resolve_cards()
    broadcast_view_change(runtime, "secret")
    return Response(status_code=204)


@router.delete("/api/secrets/{name}")
async def delete_secret(name: str, runtime: RuntimeDep) -> Response:
    """Delete a secret."""
    if not runtime.secrets.delete(name):
        raise HTTPException(status_code=404, detail="unknown secret")
    runtime.resolve_cards()
    broadcast_view_change(runtime, "secret")
    return Response(status_code=204)


@router.get("/api/system")
async def system(runtime: RuntimeDep) -> SystemView:
    """The software version and the host."""
    disk = runtime.settings.api.db_path.parent
    return SystemView(
        server=await asyncio.to_thread(local_stats, disk if disk.exists() else Path("/")),
        screen=runtime.mqtt.screen_stats if runtime.mqtt is not None else None,
    )


@router.get("/api/system/update")
async def get_system_update(runtime: RuntimeDep) -> UpdateStatus:
    """The state of the last update check or install."""
    return get_update_status(runtime.settings)


@router.post("/api/system/update/check")
async def check_system_update(runtime: RuntimeDep) -> UpdateStatus:
    """Check for an update now."""
    status = await run_update(runtime.settings, check_only=True)
    runtime.broadcaster.publish({"type": "update_status", "status": status.model_dump()})
    return status


@router.post("/api/ingest/{store}", status_code=202)
async def ingest(store: str, body: dict[str, Any], runtime: RuntimeDep) -> Response:
    """Publish a value into a store from an outside source, as a provider would."""
    if not store.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="bad store name")
    runtime.stores.get_or_create(store, stale_after_s=600.0).publish(body)
    # Through the registry, so its listeners (screens, the music
    # display) hear it as they would a provider's update.
    runtime.stores.notify(store)
    broadcast_view_change(runtime, "ingest")
    return Response(status_code=202)


@router.get("/api/debug/stores")
async def debug_stores(runtime: RuntimeDep) -> dict[str, Any]:
    """Every store's current value, for debugging."""
    return {
        "generatedAt": datetime.now(UTC).isoformat(),
        "stores": runtime.stores.snapshot(),
    }
