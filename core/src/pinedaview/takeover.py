# SPDX-License-Identifier: Apache-2.0
"""Full-screen takeovers: one card that covers every screen until it's
dismissed or its time runs out.

A voice assistant (Antigua) puts a recipe up here when it starts reading one,
or a live camera when someone's at the door, and takes it down on "stop the
display". Only one is up at a time; a new one
replaces the old. In memory only — a takeover lasts a couple of minutes, not
across a restart."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, model_validator

from pinedaview.broadcast import Broadcaster

_TICK_SECONDS = 0.5
_MAX_SECONDS = 3600


class IngredientGroup(BaseModel):
    name: str = ""
    """"For the frosting" — empty for an ungrouped list."""
    items: list[str]


class IngredientSwap(BaseModel):
    index: int = Field(ge=0)
    use: str
    """What the cook is using instead, shown after the struck-out line."""


Index = Annotated[int, Field(ge=0)]


class RecipeTakeover(BaseModel):
    """A recipe. Ingredient indexes count lines across the groups, in the
    order they're listed here; ones past the end are ignored."""

    kind: Literal["recipe", "howto"] = "recipe"
    """"howto" for a household guide (supplies instead of ingredients)."""
    title: str
    source: str = ""
    servings: str = ""
    total_min: int = 0
    ingredients: list[IngredientGroup]
    steps: list[str]
    caution: str = ""
    """A fixed safety line for a guide that involves power tools, ladders,
    harsh chemicals and the like; shown the whole time it's up."""
    stage: Literal["ingredients", "steps"] | None = None
    """What's being read: the ingredient list or the steps. None goes by
    current_step (steps once there is one)."""
    current_step: int | None = Field(default=None, ge=0)
    """The step being read aloud (0-based), highlighted; None for none."""
    current_ingredients: list[Index] = []
    """Lines highlighted: the one being checked or asked about, or the ones
    the current step uses."""
    checked: list[Index] = []
    """Lines the cook already said they have."""
    skipped: list[Index] = []
    """Lines being left out, struck through."""
    swaps: list[IngredientSwap] = []


class CameraTakeover(BaseModel):
    """A camera's live video, full screen. With Home Assistant configured
    (CameraService) this server starts the livestream while it's up;
    otherwise whoever put it up does."""

    kind: Literal["camera"]
    camera: str
    """A name from [cameras.streams]."""
    title: str = ""
    """"Front door"."""
    caption: str = ""
    """Under the video: "Identifying…", then who it is."""
    pip_camera: str | None = None
    """An optional second camera in [cameras.streams] for Picture-in-Picture."""
    pip_title: str = ""
    """"Garage"."""


class AlarmTakeover(BaseModel):
    """An alarm going off: its time and label, big, until it's dismissed."""

    kind: Literal["alarm"]
    label: str
    fires_at: datetime


class ImageItem(BaseModel):
    id: str
    """Letter or numeral: 'A', 'B', '1', '2'."""
    url: str
    """Direct image URL."""
    thumb_url: str | None = None
    """Optional fast thumbnail URL."""
    title: str = ""
    """Image or source title."""
    source: str = ""
    """Host or publisher domain: 'wikipedia.org', 'unsplash.com'."""
    snippet: str = ""
    """Context snippet or caption."""
    aspect_ratio: float = 1.0
    """Width / height ratio for layout packing."""


class ImageGroup(BaseModel):
    """One side of a comparison ("Fuji apples" vs "Honeycrisp apples")."""

    label: str
    ids: list[str]
    """Which of the card's images are on this side, in order."""


class ImageSearchTakeover(BaseModel):
    """A visual collage of image search results, tiled in an interlocking
    mosaic layout with letter badges (A, B, C...) for voice-guided inspection."""

    kind: Literal["image_search"] = "image_search"
    query: str
    images: list[ImageItem]
    highlight: str | None = None
    """Currently highlighted image id ('A', 'B', etc.), or None."""
    groups: list[ImageGroup] = Field(default_factory=list)
    """For a comparison: the images split into labelled sides, shown as
    columns. Empty for a plain search."""

    @model_validator(mode="after")
    def _groups_name_images(self) -> ImageSearchTakeover:
        known = {i.id for i in self.images}
        for g in self.groups:
            missing = [i for i in g.ids if i not in known]
            if missing:
                raise ValueError(f"group {g.label!r} names unknown images {missing}")
        return self


class RecipeChoice(BaseModel):
    """One recipe to choose from: its letter, what it is, and its photos."""

    id: str
    """'A', 'B', 'C': what's said to pick it."""
    title: str
    source: str = ""
    """The site: 'Allrecipes'."""
    rating: float = Field(default=0, ge=0, le=5)
    """Stars out of 5; 0 for none."""
    rating_count: int = Field(default=0, ge=0)
    total_min: int = Field(default=0, ge=0)
    servings: str = ""
    """'serves 4', 'makes 1 loaf'."""
    images: list[str] = []
    """Which of the card's images are this recipe's, best first."""


class RecipeChoicesTakeover(BaseModel):
    """A few recipes for one dish side by side, each with photos from its
    own page, to pick one by its letter ("which one would you like? A, B,
    or C?"). Picking one replaces this with that recipe's card."""

    kind: Literal["recipe_choices"] = "recipe_choices"
    dish: str
    """What was asked for: 'chia seed pudding'."""
    images: list[ImageItem]
    choices: list[RecipeChoice] = Field(min_length=1, max_length=4)
    highlight: str | None = None
    """A choice's letter to light up, or None."""

    @model_validator(mode="after")
    def _choices_name_images(self) -> RecipeChoicesTakeover:
        known = {i.id for i in self.images}
        for c in self.choices:
            missing = [i for i in c.images if i not in known]
            if missing:
                raise ValueError(f"choice {c.id!r} names unknown images {missing}")
        return self


class MapPin(BaseModel):
    """One place on a map, by its letter."""

    id: str = Field(pattern=r"^[A-H]$")
    """'A', 'B': what's said to ask about it ("how long to B")."""
    lat: float = Field(ge=-85, le=85)
    lon: float = Field(ge=-180, le=180)
    label: str
    """"Lowe's"."""
    detail: str = ""
    """"Main Street · North Loop": where it is."""
    eta: str = ""
    """"9 min": the drive there, when it's known; the screen shows it big."""


class MapTakeover(BaseModel):
    """Places on a map, lettered to ask about, with the drive to one of them
    when there's a route. The screen picks the zoom that fits the pins, the
    route and its start, and draws them over Esri's keyless tiles (the radar
    card's)."""

    kind: Literal["map"] = "map"
    title: str
    pins: list[MapPin] = Field(min_length=1, max_length=8)
    route: list[tuple[float, float]] = Field(default_factory=list, max_length=1000)
    """The drive as [lat, lon] points, start to finish; empty for none."""
    start: tuple[float, float] | None = None
    """Where the route starts, drawn as a dot. None: no start shown."""
    highlight: str | None = None
    """A pin's letter to light up, or None."""

    @model_validator(mode="after")
    def _distinct_letters(self) -> MapTakeover:
        ids = [p.id for p in self.pins]
        if len(set(ids)) != len(ids):
            raise ValueError(f"pins repeat a letter: {ids}")
        return self


class ChartSeries(BaseModel):
    """One line (or set of bars) on a chart."""

    name: str
    """"High", "Low", "Indoor": the legend."""
    values: list[float | None] = Field(min_length=1, max_length=48)
    """One per x label; None for a gap (a missing hour)."""


class ChartTakeover(BaseModel):
    """A few numbers over time or across days, for Antigua's "graph that":
    the week's highs and lows, a stock's month, the house's temperature since
    yesterday. Drawn on the screen as plain SVG; at most three series."""

    kind: Literal["chart"] = "chart"
    title: str
    """"This week's temperatures"."""
    takeaway: str = ""
    """The one line Antigua says aloud: "Warmest Thursday at 74"."""
    unit: str = ""
    """"°", "%", "$": put after each value on the axis and the labels."""
    x: list[str] = Field(min_length=2, max_length=48)
    """The labels along the bottom: "Thu", "3 PM", "Nov 12"."""
    series: list[ChartSeries] = Field(min_length=1, max_length=3)
    style: Literal["line", "bar"] = "line"

    @model_validator(mode="after")
    def _one_value_per_label(self) -> ChartTakeover:
        for s in self.series:
            if len(s.values) != len(self.x):
                n, labels = len(s.values), len(self.x)
                raise ValueError(f"series {s.name!r} has {n} values for {labels} labels")
            if all(v is None for v in s.values):
                raise ValueError(f"series {s.name!r} has no values")
        return self


class TvEpisode(BaseModel):
    """One line of a TV show card's season list."""

    number: str
    """"11", or "S" for a special."""
    name: str = ""
    date: str = ""
    """As it should read: "Dec 2"."""
    state: Literal["aired", "next", "upcoming"] = "upcoming"
    """Aired ones are dimmed, the next one lit."""


class TvHeadline(BaseModel):
    """The big block: the next episode, or what's known instead."""

    label: str
    """"Next episode", "Season 3", "Ended"."""
    big: str
    """"Tomorrow, 7 PM", "No date yet", "2005 to 2013"."""
    detail: str = ""
    """"Episode 11 · "My Fangs Feel a Little Sharp Today" · 90 min"."""


class TvShowTakeover(BaseModel):
    """A TV show for Antigua's "show me" after a TV answer: its poster, the
    next episode big, and the season's episodes. Antigua writes every line as
    it should read (days and times in the household's time zone); this
    server only draws it, and fetches the poster (image_proxy)."""

    kind: Literal["tv_show"] = "tv_show"
    title: str
    subtitle: str = ""
    """"CBS · Wednesdays at 7 PM · Season 51 of 51"."""
    images: list[ImageItem] = Field(default_factory=list, max_length=1)
    """The poster, id "P"; empty for none."""
    following: bool = False
    """The household follows it (Antigua tells its news in the morning)."""
    headline: TvHeadline | None = None
    season: str = ""
    """The list's heading: "Season 51"."""
    episodes: list[TvEpisode] = Field(default_factory=list, max_length=40)
    hint: str = ""
    """A thing to say next: "when's the finale"."""


class MovieScore(BaseModel):
    value: str
    """"91%", "7.8", "78"."""
    label: str
    """"Rotten Tomatoes critics"."""


class MovieFact(BaseModel):
    label: str
    """"In theaters", "Digital", "Streaming"."""
    value: str
    dim: bool = False
    """Not yet / not known: drawn quieter."""


class MovieCastMember(BaseModel):
    name: str
    role: str = ""
    image: str | None = None
    """An image id on the card ("C0"), or None for initials."""


class MovieTime(BaseModel):
    time: str
    """"7:00 XD"."""
    state: Literal["past", "next", "upcoming"] = "upcoming"


class MovieTakeover(BaseModel):
    """A movie for Antigua's "show me" after a movie answer: the poster,
    scores, release dates, cast, and today's times at the household's
    theater. Antigua writes every line as it should read; this server only
    draws it and fetches the pictures (image_proxy)."""

    kind: Literal["movie"] = "movie"
    title: str
    subtitle: str = ""
    """"PG-13 · 2 h 18 min · Drama · 2026"."""
    images: list[ImageItem] = Field(default_factory=list, max_length=8)
    """The poster ("P") and cast photos ("C0"…)."""
    scores: list[MovieScore] = Field(default_factory=list, max_length=3)
    facts: list[MovieFact] = Field(default_factory=list, max_length=4)
    cast: list[MovieCastMember] = Field(default_factory=list, max_length=6)
    times_label: str = ""
    """"Tinseltown 290 today"."""
    times: list[MovieTime] = Field(default_factory=list, max_length=8)
    price: str = ""
    """"Typically about $13 · XD +$4"."""
    hint: str = ""


class ShowtimesFormat(BaseModel):
    name: str
    """"STANDARD", "XD"."""
    times: list[MovieTime] = Field(min_length=1, max_length=10)


class ShowtimesMovie(BaseModel):
    title: str
    meta: str = ""
    """"PG-13 · 2 h 18 m · 91%"."""
    image: str | None = None
    formats: list[ShowtimesFormat] = Field(min_length=1, max_length=3)


class ShowtimesDay(BaseModel):
    label: str
    """"Today", "Wed 2"."""
    active: bool = False


class ShowtimesTakeover(BaseModel):
    """A theater's movies for a day, one row each with its times by format,
    for "show me what's playing tonight"."""

    kind: Literal["showtimes"] = "showtimes"
    theater: str
    badge: str = ""
    """"Your theater"."""
    days: list[ShowtimesDay] = Field(default_factory=list, max_length=7)
    images: list[ImageItem] = Field(default_factory=list, max_length=8)
    """Posters, ids "M0"…."""
    movies: list[ShowtimesMovie] = Field(min_length=1, max_length=8)
    footer: str = ""
    hint: str = ""


class PersonCredit(BaseModel):
    title: str
    meta: str = ""
    """"2023 · Mara"."""
    image: str | None = None


class PersonTakeover(BaseModel):
    """An actor or director: the photo, what they're in now, and what
    they're known for."""

    kind: Literal["person"] = "person"
    name: str
    subtitle: str = ""
    images: list[ImageItem] = Field(default_factory=list, max_length=8)
    """The photo ("P") and posters ("K0"…, "N")."""
    now_label: str = ""
    """"In theaters now", "Coming soon"."""
    now: PersonCredit | None = None
    known_for: list[PersonCredit] = Field(default_factory=list, max_length=5)
    hint: str = ""


class ProfileItem(BaseModel):
    title: str
    meta: str = ""
    """"1966", "1861-1865", "Vocals, guitar"."""
    image: str | None = None


class ProfileTakeover(BaseModel):
    """Anyone with a Wikipedia article, for Antigua's "show me" after "who
    was …": their photo full-bleed, the name, a few facts, and one row that
    fits who they are (a band's members, a politician's offices, albums,
    works, films)."""

    kind: Literal["profile"] = "profile"
    kicker: str = "Person"
    """"Musician", "Artist", "Historical figure", "Band"."""
    name: str
    subtitle: str = ""
    summary: str = ""
    """A sentence or two from their article."""
    images: list[ImageItem] = Field(default_factory=list, max_length=12)
    """The photos ("P", "G1"...) and the row's pictures."""
    photos: list[str] = Field(default_factory=list, max_length=5)
    """Image ids drawn full-bleed in turn, crossfading; empty means "P"."""
    facts: list[MovieFact] = Field(default_factory=list, max_length=6)
    row_label: str = ""
    row_style: Literal["tiles", "faces", "text"] = "tiles"
    row: list[ProfileItem] = Field(default_factory=list, max_length=5)
    hint: str = ""


class ComingRelease(BaseModel):
    title: str
    meta: str = ""
    date: str = ""
    """"Fri 18"."""
    image: str | None = None
    watchlist: bool = False


class ComingDigital(BaseModel):
    date: str
    title: str


class ComingSoonTakeover(BaseModel):
    """What's coming to theaters, with posters, and what's coming to
    digital, for "show me what's coming out"."""

    kind: Literal["coming_soon"] = "coming_soon"
    title: str
    """"This weekend", "December"."""
    images: list[ImageItem] = Field(default_factory=list, max_length=6)
    theaters: list[ComingRelease] = Field(default_factory=list, max_length=5)
    digital: list[ComingDigital] = Field(default_factory=list, max_length=6)
    hint: str = ""

    @model_validator(mode="after")
    def _something(self) -> ComingSoonTakeover:
        if not self.theaters and not self.digital:
            raise ValueError("nothing coming: theaters and digital are both empty")
        return self


class GameTakeover(BaseModel):
    """A NES game (pinedaview.games), played with the kiosk's controller.
    The screen runs it and keeps its save state on this server; "paused" is
    the voice pause — taking it off, the screen counts 3-2-1 before play
    goes on. The screen saves and takes the card down itself after five
    idle minutes."""

    kind: Literal["game"]
    game: str
    """Its slug in /api/games: "tetris-zero"."""
    title: str
    """"Tetris Zero"."""
    paused: bool = False


class VoiceSpot(BaseModel):
    """One of the three places in the room a voice is recorded from."""

    label: str
    """"Arm's length", "10 feet away", "Across the room"."""
    hint: str = ""
    total: int = Field(default=0, ge=0)
    """Recordings planned there (wake words and sentences)."""
    wakes: int = Field(default=0, ge=0)
    done: int = Field(default=0, ge=0)
    state: Literal["done", "now", "next"] = "next"


class VoiceResult(BaseModel):
    label: str
    heard: int = Field(ge=0)
    tried: int = Field(ge=0)


class VoiceStep(BaseModel):
    """Where a voice-training session is. The screen fills `prompt` as the
    mic hears speech (the antigua/voice_level events carry the level)."""

    id: str = ""
    """The recording's id, matching voice_level events; "" between them."""
    stage: Literal["setup", "move", "wake", "sentence", "done", "stopped", "scan", "take"]
    """"scan" and "take" are "train my voice" (recording someone so Antigua
    can speak in their voice): the QR for the phone page, then the passage
    being recorded at the kitchen mic. The rest are "improve voice recognition"."""
    spot: int = Field(default=0, ge=0, le=2)
    spots: list[VoiceSpot] = Field(default_factory=list, max_length=3)
    prompt: str = ""
    """What to say ("Alexa", a sentence), the spot to go to, or the question."""
    sub: str = ""
    result: list[VoiceResult] = Field(default_factory=list, max_length=3)
    """On "done": how many wake words were heard from each spot."""
    qr: str = Field(default="", max_length=300, pattern=r"^(https?://\S+)?$")
    """On "scan": the link the QR code opens (the LAN phone page)."""
    recording: bool = False
    """On "take": the kitchen mic is recording right now."""


class VoiceTrainingTakeover(BaseModel):
    """Antigua's guided voice training ("Alexa, train my voice"): one card
    for the whole session, changed step by step with TakeoverUpdate.voice."""

    kind: Literal["voice_training"] = "voice_training"
    name: str = ""
    """Whose voice, once they've said and confirmed it."""
    lang: Literal["en", "es"] = "en"
    """The session's language: the screen's own words follow it."""
    step: VoiceStep


ALARM_SECONDS = 600
"""How long a ringing alarm stays up if nobody dismisses it."""

Card = (
    RecipeTakeover
    | CameraTakeover
    | AlarmTakeover
    | ImageSearchTakeover
    | RecipeChoicesTakeover
    | MapTakeover
    | ChartTakeover
    | TvShowTakeover
    | MovieTakeover
    | ShowtimesTakeover
    | PersonTakeover
    | ComingSoonTakeover
    | ProfileTakeover
    | GameTakeover
    | VoiceTrainingTakeover
)
PictureCard = (
    ImageSearchTakeover
    | RecipeChoicesTakeover
    | TvShowTakeover
    | MovieTakeover
    | ShowtimesTakeover
    | PersonTakeover
    | ComingSoonTakeover
    | ProfileTakeover
)
"""Cards whose pictures this server fetches for the screen (image_proxy)."""


class TakeoverRequest(BaseModel):
    card: Card
    seconds: float = Field(default=120, gt=0, le=_MAX_SECONDS)


class ProfilePhotos(BaseModel):
    """Better photos for a people card that's already up, chosen after it
    went up. Applied only while that person's card is the one showing."""

    name: str
    images: list[ImageItem] = Field(max_length=12)
    photos: list[str] = Field(max_length=5)


class TakeoverUpdate(BaseModel):
    """What's being read on the card that's up. Only the fields sent change;
    the rest keep their values."""

    profile: ProfilePhotos | None = None
    """A people card's photos and pictures, for the person named; ignored
    when someone else's card (or another kind) is up."""

    stage: Literal["ingredients", "steps"] | None = None
    current_step: int | None = Field(default=None, ge=0)
    current_ingredients: list[Index] | None = None
    checked: list[Index] | None = None
    skipped: list[Index] | None = None
    swaps: list[IngredientSwap] | None = None
    caption: str | None = None
    """A camera's caption (who's at the door, once known)."""
    highlight: str | None = None
    """For an image search takeover: which image is highlighted ('A', 'B'...);
    for recipe choices, which choice."""
    paused: bool | None = None
    """For a game: paused by voice (true) or going again (false)."""
    voice: VoiceTrainingTakeover | None = None
    """For voice training: the session's next step (and name); ignored when
    another kind of card is up."""
    seconds: float | None = Field(default=None, gt=0, le=_MAX_SECONDS)
    """Keep the card up this long from now instead of its time left (a new
    picture opened on a collage gets its own time)."""


_SCALARS = ("stage", "current_step", "caption", "highlight", "paused")
"""TakeoverUpdate fields that aren't lists: a null sent for one isn't []."""


class Takeover(BaseModel):
    card: Card
    shown_at: datetime
    expires_at: datetime


def _same_camera(a: Card, b: CameraTakeover) -> bool:
    return isinstance(a, CameraTakeover) and a.camera == b.camera and a.pip_camera == b.pip_camera


def _with(card: Card, fields: dict[str, object]) -> Card:
    allowed = set(type(card).model_fields.keys())
    applicable = {k: v for k, v in fields.items() if k in allowed}
    return type(card).model_validate({**card.model_dump(), **applicable})


def _for_this_card(card: Card, sent: dict[str, Any]) -> bool:
    """Unpack an update's card-specific parts (a people card's photos, a
    voice-training step) into `sent`. False when they're for a card that
    isn't the one up: the update is dropped."""
    profile = sent.pop("profile", None)
    voice = sent.pop("voice", None)
    if voice is not None:
        if not isinstance(card, VoiceTrainingTakeover):
            return False
        sent.update(name=voice["name"], step=voice["step"], lang=voice.get("lang", "en"))
    if profile is not None:
        if not isinstance(card, ProfileTakeover) or card.name != profile["name"]:
            return False
        sent.update(images=profile["images"], photos=profile["photos"])
    return True


class TakeoverService:
    """The one card that's up. A camera interrupts: put up over a recipe (or
    an alarm), it sets that card aside, its clock stopped, and brings it
    back when the camera's time runs out or it's released — the screen goes
    back to what it was doing. Clearing ("stop the display") takes both."""

    def __init__(self, broadcaster: Broadcaster) -> None:
        self._broadcaster = broadcaster
        self._current: Takeover | None = None
        self._aside: tuple[Card, timedelta, timedelta] | None = None
        """The card a camera interrupted: (card, time it had left, its full time)."""
        self._listeners: list[Callable[[Takeover | None], None]] = []

    @property
    def covering(self) -> Card | None:
        """The card a camera that's up set aside, to come back after it."""
        return self._aside[0] if self._aside is not None else None

    def on_change(self, listener: Callable[[Takeover | None], None]) -> None:
        """Called with the card that's up (None for none) after every show,
        restore, clear and expiry — not for a change to what's being read."""
        self._listeners.append(listener)

    def current(self, now: datetime | None = None) -> Takeover | None:
        cur = self._current
        if cur is not None and cur.expires_at <= (now or datetime.now(UTC)):
            return None
        return cur

    def show(self, card: Card, seconds: float) -> Takeover:
        now = datetime.now(UTC)
        cur = self.current(now)
        until = now + timedelta(seconds=seconds)
        if isinstance(card, CameraTakeover):
            if isinstance(cur, Takeover) and _same_camera(cur.card, card):
                # Already watching it: more time, not a fresh card (the
                # screen doesn't play the opening again).
                self._current = cur.model_copy(update={"expires_at": max(cur.expires_at, until)})
                self._broadcaster.publish({"type": "takeover", "action": "update"})
                return self._current
            if cur is not None and not isinstance(cur.card, CameraTakeover):
                self._aside = (cur.card, cur.expires_at - now, cur.expires_at - cur.shown_at)
        else:
            self._aside = None
        self._current = Takeover(card=card, shown_at=now, expires_at=until)
        self._publish("show")
        return self._current

    def update(self, change: TakeoverUpdate) -> Takeover | None:
        """Change what's being read on the card that's up — only the fields
        `change` sets — keeping its time left. Nothing up (dismissed,
        expired) stays that way: None. A recipe set aside under a camera
        keeps up with the reading, so it comes back on the right step."""
        cur = self.current()
        if cur is None:
            return None
        sent = change.model_dump(exclude_unset=True)
        seconds = sent.pop("seconds", None)
        if not _for_this_card(cur.card, sent):
            return cur
        # Lists can't be None on the card; a null sent for one clears it.
        fields = {k: ([] if v is None and k not in _SCALARS else v) for k, v in sent.items()}
        for scalar in ("caption", "paused"):
            if fields.get(scalar) is None:
                fields.pop(scalar, None)
        if isinstance(cur.card, CameraTakeover) and self._aside is not None:
            card, left, total = self._aside
            reading = {k: v for k, v in fields.items() if k != "caption"}
            if reading:
                card = _with(card, reading)
            if seconds is not None:  # the time is the card's, not the camera's
                left = timedelta(seconds=seconds)
                total = max(total, left)
            self._aside = (card, left, total)
            seconds = None
        # Fields for the other kind of card are ignored.
        update: dict[str, object] = {"card": _with(cur.card, fields)}
        if seconds is not None:
            update["expires_at"] = datetime.now(UTC) + timedelta(seconds=seconds)
        self._current = cur.model_copy(update=update)
        self._broadcaster.publish({"type": "takeover", "action": "update"})
        return self._current

    def clear(self) -> bool:
        self._aside = None
        if self._current is None:
            return False
        self._current = None
        self._publish("clear")
        return True

    def release(self, camera: str | None = None) -> bool:
        """End the camera that's up (`camera`, or any): the card it set aside
        comes back, else the screen. False when no (such) camera was up."""
        cur = self.current()
        if cur is None or not isinstance(cur.card, CameraTakeover):
            return False
        if camera is not None and cur.card.camera != camera:
            return False
        self._end_camera(datetime.now(UTC))
        return True

    def _end_camera(self, now: datetime) -> None:
        aside, self._aside = self._aside, None
        if aside is None or aside[1] <= timedelta(0):
            self._current = None
            self._publish("clear")
            return
        card, left, total = aside
        # Its clock picks up where it stopped; the drain shows the same share left.
        self._current = Takeover(card=card, shown_at=now + left - total, expires_at=now + left)
        self._publish("show")

    def _publish(self, action: str) -> None:
        self._broadcaster.publish({"type": "takeover", "action": action})
        for listener in self._listeners:
            listener(self._current)

    def _expire(self, now: datetime) -> None:
        cur = self._current
        if cur is not None and cur.expires_at <= now:
            if isinstance(cur.card, CameraTakeover):
                self._end_camera(now)
            else:
                self.clear()

    async def run(self) -> None:
        while True:
            await asyncio.sleep(_TICK_SECONDS)
            self._expire(datetime.now(UTC))
