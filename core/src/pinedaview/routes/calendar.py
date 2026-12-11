# SPDX-License-Identifier: Apache-2.0
"""Google and Apple calendar connections and their pickers."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Literal

from fastapi import (
    APIRouter,
    Form,
    Request,
    Response,
)
from fastapi.responses import (
    HTMLResponse,
)
from pydantic import BaseModel, Field

from pinedaview import caldav_client, google_oauth
from pinedaview.connect_page import (
    render_apple_form,
    render_error,
    render_not_configured,
    render_picker,
)
from pinedaview.routes.deps import RuntimeDep, broadcast_view_change, existing_calendar_selection

if TYPE_CHECKING:
    from pinedaview.runtime import Runtime

logger = logging.getLogger(__name__)

router = APIRouter()


class CalendarSource(BaseModel):
    """One calendar that can appear on the calendar card."""

    calendar_id: str = Field(alias="calendarId")
    label: str
    color: str | None = None
    selected: bool = False
    type: Literal["google", "apple", "ics"] = "google"


class CalendarSourcesUpdate(BaseModel):
    """Which calendars to show."""

    sources: list[CalendarSource]


class CalendarAccountView(BaseModel):
    """The connected Google account."""

    connected: bool
    email: str | None = None


class AppleCalendarAccountView(BaseModel):
    """The connected iCloud account."""

    connected: bool
    apple_id: str | None = None


def _drop_calendar_sources_of_type(runtime: Runtime, source_type: str) -> None:
    """Forget one backend's saved calendars (Google or Apple).

    Disconnecting one leaves the other's untouched.
    """
    kept = [
        s
        for s in runtime.card_settings.get("calendar", {}).get("sources", [])
        if isinstance(s, dict) and s.get("type", "google") != source_type
    ]
    runtime.card_settings["calendar"] = {
        **runtime.card_settings.get("calendar", {}),
        "sources": kept,
    }
    runtime.save_card_settings()


async def _refreshed_picker_html(
    runtime: Runtime, *, client_id: str, client_secret: str
) -> str | None:
    """Re-fetch the connected account's calendar list without a full OAuth round trip.

    This lets a newly-shared calendar show up just by revisiting the
    connect page. Returns ``None`` if there's no connected account yet, or the
    refresh itself fails (a revoked token), so the caller can fall back to a
    full reconnect.
    """
    raw = runtime.secrets.get("google_calendar_account")
    if not raw:
        return None
    try:
        account = json.loads(raw)
        tokens = await google_oauth.ensure_fresh(
            runtime.http, account=account, client_id=client_id, client_secret=client_secret
        )
        calendars = await google_oauth.fetch_calendar_list(
            runtime.http, access_token=tokens.access_token
        )
    except (ValueError, KeyError, google_oauth.OAuthError):
        return None
    if tokens.access_token != account.get("access_token"):
        runtime.secrets.set("google_calendar_account", json.dumps({**account, **tokens.as_dict()}))
    return render_picker(
        email=str(account.get("email") or ""),
        calendars=calendars,
        existing_selection=existing_calendar_selection(runtime),
    )


@router.get("/connect-calendar", response_class=HTMLResponse, include_in_schema=False)
async def connect_calendar(request: Request, runtime: RuntimeDep) -> Response:
    """The Google calendar connect page."""
    client_id = runtime.secrets.get("google_calendar_client_id")
    client_secret = runtime.secrets.get("google_calendar_client_secret")
    bounce_url = runtime.settings.calendar.bounce_url
    if not client_id or not bounce_url:
        return HTMLResponse(render_not_configured())
    if client_secret:
        refreshed = await _refreshed_picker_html(
            runtime, client_id=client_id, client_secret=client_secret
        )
        if refreshed is not None:
            return HTMLResponse(refreshed)
    nonce, verifier = runtime.oauth_pending.create()
    return_url = f"{request.url.scheme}://{request.url.netloc}/api/calendar/oauth/finish"
    state = google_oauth.encode_state(nonce=nonce, return_url=return_url)
    authorize_url = google_oauth.build_authorize_url(
        client_id=client_id, redirect_uri=bounce_url, state=state, code_verifier=verifier
    )
    return Response(status_code=302, headers={"Location": authorize_url})


class _SignInError(Exception):
    """A Google sign-in that can't finish."""

    def __init__(self, page: str) -> None:
        """Keep the page to show instead."""
        super().__init__(page)
        self.page = page


@dataclass(frozen=True)
class _SignIn:
    """What finishing a Google sign-in needs."""

    client_id: str
    client_secret: str
    code: str
    code_verifier: str


def _check_sign_in(
    runtime: Runtime, code: str | None, state: str | None, error: str | None
) -> _SignIn:
    """Check what Google sent back against the sign-in this server started.

    Raises:
        _SignInError: With the page that explains what went wrong.
    """
    client_id = runtime.secrets.get("google_calendar_client_id")
    client_secret = runtime.secrets.get("google_calendar_client_secret")
    if not client_id or not client_secret:
        raise _SignInError(render_not_configured())
    if error:
        raise _SignInError(render_error(f"Google declined: {error}."))
    if not code or not state:
        raise _SignInError(
            render_error("Google didn't send back what we expected. Scan the QR and try again.")
        )
    try:
        nonce, _return_url = google_oauth.decode_state(state)
    except google_oauth.OAuthError as exc:
        raise _SignInError(render_error("That link looked tampered with.")) from exc
    pending = runtime.oauth_pending.pop(nonce)
    if pending is None:
        raise _SignInError(render_error("This link expired. Scan the QR code again."))
    return _SignIn(client_id, client_secret, code, pending.code_verifier)


@router.get("/api/calendar/oauth/finish", response_class=HTMLResponse, include_in_schema=False)
async def calendar_oauth_finish(
    runtime: RuntimeDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> Response:
    """Finish Google sign-in and keep the account's calendars."""
    try:
        sign_in = _check_sign_in(runtime, code, state, error)
    except _SignInError as exc:
        return HTMLResponse(exc.page)
    try:
        tokens = await google_oauth.exchange_code(
            runtime.http,
            client_id=sign_in.client_id,
            client_secret=sign_in.client_secret,
            redirect_uri=runtime.settings.calendar.bounce_url or "",
            code=sign_in.code,
            code_verifier=sign_in.code_verifier,
        )
        userinfo = await google_oauth.fetch_userinfo(runtime.http, access_token=tokens.access_token)
        calendars = await google_oauth.fetch_calendar_list(
            runtime.http, access_token=tokens.access_token
        )
    except google_oauth.OAuthError as exc:
        logger.warning("calendar connect failed: %s", exc)
        return HTMLResponse(render_error("Google didn't accept that connection. Try again."))

    email = str(userinfo.get("email") or "")
    runtime.secrets.set("google_calendar_account", json.dumps({"email": email, **tokens.as_dict()}))
    runtime.resolve_cards()
    broadcast_view_change(runtime, "secret")
    return HTMLResponse(
        render_picker(
            email=email,
            calendars=calendars,
            existing_selection=existing_calendar_selection(runtime),
        )
    )


@router.get("/api/calendar/account")
async def calendar_account(runtime: RuntimeDep) -> CalendarAccountView:
    """The connected Google account, if any."""
    raw = runtime.secrets.get("google_calendar_account")
    if not raw:
        return CalendarAccountView(connected=False)
    try:
        email = json.loads(raw).get("email")
    except (ValueError, AttributeError):
        email = None
    return CalendarAccountView(connected=True, email=email)


@router.post("/api/calendar/sources", status_code=204)
async def set_calendar_sources(body: CalendarSourcesUpdate, runtime: RuntimeDep) -> Response:
    """Choose which calendars the card shows."""
    manifest = runtime.cards.manifest("calendar")
    allowed = set(manifest.settings) if manifest is not None else {"sources"}
    # Each picker only shows one backend's calendars, so a save here only
    # ever covers that backend's types — carry any other backend's saved
    # sources forward untouched instead of wiping them.
    incoming_types = {s.type for s in body.sources}
    kept = [
        s
        for s in runtime.card_settings.get("calendar", {}).get("sources", [])
        if isinstance(s, dict) and s.get("type", "google") not in incoming_types
    ]
    sources = kept + [s.model_dump(by_alias=True) for s in body.sources]
    merged = {**runtime.card_settings.get("calendar", {}), "sources": sources}
    runtime.card_settings["calendar"] = {k: v for k, v in merged.items() if k in allowed}
    runtime.save_card_settings()
    broadcast_view_change(runtime, "card-settings")
    return Response(status_code=204)


@router.post("/api/calendar/disconnect", status_code=204)
async def disconnect_calendar(runtime: RuntimeDep) -> Response:
    """Disconnect the Google account and its calendars."""
    raw = runtime.secrets.get("google_calendar_account")
    if raw:
        try:
            account = json.loads(raw)
            if account.get("access_token"):
                await google_oauth.revoke(runtime.http, token=account["access_token"])
        except (ValueError, AttributeError):
            pass
    runtime.secrets.delete("google_calendar_account")
    _drop_calendar_sources_of_type(runtime, "google")
    runtime.resolve_cards()
    broadcast_view_change(runtime, "secret")
    return Response(status_code=204)


@router.get("/connect-apple-calendar", response_class=HTMLResponse, include_in_schema=False)
async def connect_apple_calendar(runtime: RuntimeDep) -> Response:
    """The page that connects iCloud calendars."""
    raw = runtime.secrets.get("apple_calendar_account")
    if not raw:
        return HTMLResponse(render_apple_form())
    try:
        account = json.loads(raw)
        calendars = await caldav_client.discover_calendars(
            runtime.http, apple_id=account["appleId"], app_specific_password=account["password"]
        )
    except (ValueError, KeyError, caldav_client.CalDavError):
        return HTMLResponse(render_apple_form())
    return HTMLResponse(
        render_picker(
            email=str(account.get("appleId") or ""),
            calendars=caldav_client.as_dict(calendars),
            existing_selection=existing_calendar_selection(runtime),
            source_type="apple",
        )
    )


@router.post("/api/calendar/apple/connect", response_class=HTMLResponse, include_in_schema=False)
async def apple_calendar_connect(
    runtime: RuntimeDep,
    apple_id: Annotated[str, Form()],
    password: Annotated[str, Form()],
) -> Response:
    """Connect iCloud calendars and keep their list."""
    try:
        calendars = await caldav_client.discover_calendars(
            runtime.http, apple_id=apple_id, app_specific_password=password
        )
    except caldav_client.CalDavError as exc:
        return HTMLResponse(render_apple_form(error=str(exc)))
    runtime.secrets.set(
        "apple_calendar_account", json.dumps({"appleId": apple_id, "password": password})
    )
    runtime.resolve_cards()
    broadcast_view_change(runtime, "secret")
    return HTMLResponse(
        render_picker(
            email=apple_id,
            calendars=caldav_client.as_dict(calendars),
            existing_selection=existing_calendar_selection(runtime),
            source_type="apple",
        )
    )


@router.get("/api/calendar/apple/account")
async def apple_calendar_account(runtime: RuntimeDep) -> AppleCalendarAccountView:
    """The connected iCloud account, if any."""
    raw = runtime.secrets.get("apple_calendar_account")
    if not raw:
        return AppleCalendarAccountView(connected=False)
    try:
        apple_id = json.loads(raw).get("appleId")
    except (ValueError, AttributeError):
        apple_id = None
    return AppleCalendarAccountView(connected=True, apple_id=apple_id)


@router.post("/api/calendar/apple/disconnect", status_code=204)
async def disconnect_apple_calendar(runtime: RuntimeDep) -> Response:
    """Disconnect the iCloud account and its calendars."""
    runtime.secrets.delete("apple_calendar_account")
    _drop_calendar_sources_of_type(runtime, "apple")
    runtime.resolve_cards()
    broadcast_view_change(runtime, "secret")
    return Response(status_code=204)
