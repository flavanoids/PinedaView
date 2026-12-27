// SPDX-License-Identifier: Apache-2.0
import type { components } from "./schema.gen";

type Schema = components["schemas"];

export type ViewModel = Schema["ViewModel"];
export type Hero = Schema["Hero"];
export type ViewCard = Schema["ViewCard"];
export type Ticker = Schema["Ticker"];
export type AlertBanner = Schema["AlertBanner"];
export type DisplayState = Schema["DisplayState"];
export type ConfigView = Schema["ConfigView"];
export type ConfigUpdate = Schema["ConfigUpdate"];
export type Theme = Schema["Theme"];
export type ThemeList = Schema["ThemeList"];
export type Display = Schema["Display"];
export type Grid = Schema["Grid"];
export type GridItem = Schema["GridItem"];
export type LayoutSnapshot = Schema["LayoutSnapshot"];
export type Health = Schema["Health"];
export type Timer = Schema["Timer"];
export type CardView = Schema["CardView"];
export type CardSettings = Schema["CardSettings"];
export type Photo = Schema["Photo"];
export type SecretList = Schema["SecretList"];
export type NowShowingView = Schema["NowShowingView"];
export type ScreenLook = Schema["ScreenLook"];
export type ScreenPrefs = Schema["ScreenPrefs"];
export type DisplayUpdate = Schema["DisplayUpdate"];
export type Backup = Schema["Backup"];
export type RestoreSummary = Schema["RestoreSummary"];
export type ResetSection = Schema["ResetRequest"]["section"];
export type ConnectionStatus = Schema["ConnectionStatus"];
export type CalendarChoice = Schema["CalendarChoice"];
export type CalendarSource = Schema["CalendarSource"];
export type CustomColours = Schema["CustomColours"];

export type UpdateState =
  "idle" | "checking" | "updating" | "success" | "failed";

export interface UpdateStatus {
  state: UpdateState;
  step?: string | null;
  message?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  current_version: string;
  current_commit: string;
  target_version?: string | null;
  target_commit?: string | null;
  last_checked_at?: string | null;
  updated_at?: string | null;
}

export const PROTOCOL_VERSION = "v0";

/** What a screen reports as its id: there is one display (DECISIONS 0047),
    and the server files every report under it whatever is sent. */
const SCREEN = "display";

export class ProtocolError extends Error {
  constructor(
    readonly status: number,
    readonly path: string,
    /** The server's own explanation (FastAPI's `detail`), when it gave one. */
    readonly detail?: string,
  ) {
    super(detail ?? `${path} → HTTP ${status}`);
    this.name = "ProtocolError";
  }
}

/** Someone asked Antigua for the pairing code: show `code` along the bottom
    of the screen for `expires_in` seconds; `code: null` takes it down, with
    `paired` naming the browser that just used it. */
export interface PairCodeEvent {
  code: string | null;
  expires_in?: number;
  paired?: string;
}

/** Antigua's kitchen mic while it records a voice-training step: how loud
    (0–1) and how much speech so far, about ten times a second; `done` when
    the window closes, with whether the wake word would have woken her. */
export interface VoiceLevelEvent {
  step: string;
  level?: number;
  voiced_s?: number;
  left_s?: number;
  done?: boolean;
  woke?: boolean;
}

export interface StreamHandlers {
  onView(view: ViewModel): void;
  onUpdateStatus?(status: UpdateStatus): void;
  onPairCode?(event: PairCodeEvent): void;
  onVoiceLevel?(event: VoiceLevelEvent): void;
  onError?(error: Event): void;
}

/** One animation's frame timing (POST /api/now-showing/motion). */
export type ClockVideoSpec = Schema["ClockVideoSpec"];
export type ClockVideoStatus = Schema["ClockVideoStatus"];
export type ClockVideoMinute = Schema["ClockVideoMinute"];

export interface MotionReport {
  what: string;
  frames: number;
  ms: number;
  fps: number;
  p50: number;
  p95: number;
  worst: number;
  /** Something went wrong (a slow melt, clips dropping frames): logged at
      INFO; the rest only at DEBUG. */
  anomaly?: boolean;
  detail?: string;
}

const STREAM_RETRY_MIN_MS = 2_000;
const STREAM_RETRY_MAX_MS = 30_000;

export function createClient(baseUrl: string) {
  const base = baseUrl.replace(/\/$/, "");

  async function call<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(base + path, {
      ...init,
      headers: { "content-type": "application/json", ...init?.headers },
    });
    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as {
        detail?: unknown;
      } | null;
      const detail = typeof body?.detail === "string" ? body.detail : undefined;
      throw new ProtocolError(response.status, path, detail);
    }
    return response.status === 204
      ? (undefined as T)
      : ((await response.json()) as T);
  }

  const post = <T>(path: string, body: unknown) =>
    call<T>(path, { method: "POST", body: JSON.stringify(body) });

  return {
    health: () => call<Health>("/api/health"),
    view: () => call<ViewModel>("/api/view"),

    getConfig: () => call<ConfigView>("/api/config"),
    updateConfig: (patch: ConfigUpdate) =>
      post<ConfigView>("/api/config", patch),
    detectLocation: () =>
      call<Schema["DetectedLocationView"] | null>("/api/setup/detect-location"),
    completeSetup: () => post<ConfigView>("/api/setup/complete", {}),
    /** Put one Settings section back to its defaults. */
    resetSection: (body: Schema["ResetRequest"]) =>
      post<ConfigView>("/api/config/reset", body),
    exportSettings: () => call<Backup>("/api/config/backup"),
    restoreSettings: (backup: Backup) =>
      post<RestoreSummary>("/api/config/restore", backup),

    listThemes: () => call<ThemeList>("/api/themes"),
    applyTheme: (name: string) =>
      post<ThemeList>("/api/themes/apply", { name }),
    createCustomTheme: (body: Schema["CustomColours"]) =>
      post<Theme>("/api/themes/custom", body),
    updateCustomTheme: (name: string, body: Schema["CustomColours"]) =>
      call<Theme>(`/api/themes/custom/${encodeURIComponent(name)}`, {
        method: "PUT",
        body: JSON.stringify(body),
      }),
    deleteCustomTheme: (name: string) =>
      call<void>(`/api/themes/custom/${encodeURIComponent(name)}`, {
        method: "DELETE",
      }),

    /** The display's settings: the look and the screen's own, merged. */
    display: () => call<Display>("/api/display"),
    updateDisplay: (body: DisplayUpdate) =>
      call<Display>("/api/display", {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    /** Hand-placed layout; null goes back to the automatic one. */
    setGrid: (grid: Grid | null) =>
      call<Display>("/api/display/grid", {
        method: "PUT",
        body: JSON.stringify({ grid }),
      }),
    gridHistory: () => call<LayoutSnapshot[]>("/api/display/grid/history"),
    /** This screen's dashboard is up (a peek past the held clock, Settings):
        sent every 30 s while it is, so card-only feeds keep their pace and
        refresh now if they idled under the clock. Best-effort: never throws. */
    reportAwake: () =>
      call<void>("/api/display/awake", { method: "POST" }).catch(
        () => undefined,
      ),
    /** The display's size, now and when it turns (ignored from a mirror). */
    reportViewport: (w: number, h: number) =>
      call<void>("/api/display/viewport", {
        method: "PUT",
        body: JSON.stringify({ w, h }),
      }),

    listCards: () => call<CardView[]>("/api/cards"),
    getCardSettings: (id: string) =>
      call<CardSettings>(`/api/cards/${id}/settings`),
    setCardSettings: (id: string, values: Record<string, unknown>) =>
      call<CardSettings>(`/api/cards/${id}/settings`, {
        method: "PUT",
        body: JSON.stringify({ values }),
      }),

    listSecrets: () => call<SecretList>("/api/secrets"),
    setSecret: (name: string, value: string) =>
      call<void>(`/api/secrets/${name}`, {
        method: "PUT",
        body: JSON.stringify({ value }),
      }),
    deleteSecret: (name: string) =>
      call<void>(`/api/secrets/${name}`, { method: "DELETE" }),

    /** Settings → Connect: every outside service, and whether it's hooked up. */
    listConnections: () => call<ConnectionStatus[]>("/api/connect"),
    connectAppleCalendar: (body: Schema["AppleCalendarConnect"]) =>
      call<CalendarChoice[]>("/api/connect/apple-calendar", {
        method: "PUT",
        body: JSON.stringify(body),
      }),
    disconnectAppleCalendar: () =>
      post<void>("/api/calendar/apple/disconnect", {}),
    disconnectGoogleCalendar: () => post<void>("/api/calendar/disconnect", {}),
    /** The calendars a connected account can show, ticked if they're shown. */
    calendarChoices: (
      backend: "apple-calendar" | "google-calendar" | "calendar-links",
    ) =>
      call<CalendarChoice[]>(
        backend === "calendar-links"
          ? "/api/connect/calendar-links"
          : `/api/connect/${backend}/calendars`,
      ),
    /** Replaces the shown calendars of each backend named in `sources`. */
    setCalendarSources: (sources: CalendarSource[]) =>
      post<void>("/api/calendar/sources", { sources }),
    addCalendarLink: (body: Schema["CalendarLinkAdd"]) =>
      post<CalendarChoice>("/api/connect/calendar-links", body),
    removeCalendarLink: (id: string) =>
      call<void>(`/api/connect/calendar-links/${id}`, { method: "DELETE" }),
    connect: (
      id: "home-assistant" | "antigua" | "cameras" | "airplay",
      body:
        | Schema["HomeAssistantConnect"]
        | Schema["AntiguaConnect"]
        | Schema["CamerasConnect"]
        | Schema["MqttConnect"],
    ) =>
      call<void>(`/api/connect/${id}`, {
        method: "PUT",
        body: JSON.stringify(body),
      }),
    disconnect: (id: "home-assistant" | "antigua" | "airplay") =>
      call<void>(`/api/connect/${id}`, { method: "DELETE" }),

    listPhotos: () => call<Photo[]>("/api/photos"),
    photoUrl: (name: string) => `${base}/api/photos/${name}`,
    photoThumbUrl: (name: string) => `${base}/api/photos/${name}/thumb`,
    /** Screen-sized copy for the slideshow (falls back to the original). */
    photoDisplayUrl: (name: string) => `${base}/api/photos/${name}/display`,
    /** Transparent foreground subject cutout (WebP) for depth clock mode. */
    photoSubjectUrl: (name: string) => `${base}/api/photos/${name}/subject`,
    /** The cutout 96 px wide (PNG, alpha kept): where the subject is, for
        the Photo Clock to read without decoding the whole cutout. */
    photoMaskUrl: (name: string) => `${base}/api/photos/${name}/mask`,
    /** The clip (H.264, silent) that plays over a photo made from a Live
        Photo saved as a video; only when `photo.motion`. */
    photoMotionUrl: (name: string) => `${base}/api/photos/${name}/motion`,
    deletePhoto: (name: string) =>
      call<void>(`/api/photos/${name}`, { method: "DELETE" }),
    rotatePhoto: (name: string, degrees: number) =>
      call<Photo>(`/api/photos/${name}/rotate?degrees=${degrees}`, {
        method: "POST",
      }),
    reorderPhotos: (names: string[]) =>
      call<Photo[]>("/api/photos/reorder", {
        method: "POST",
        body: JSON.stringify({ names }),
      }),
    photoToWallpaper: (name: string) =>
      call<void>(`/api/photos/${name}/use-as-wallpaper`, { method: "POST" }),
    /** The owner's upload: straight into the slideshow, whatever the guest policy. */
    uploadPhoto: async (file: File): Promise<Photo> => {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch(`${base}/api/photos/library`, {
        method: "POST",
        body: form,
      });
      if (!response.ok)
        throw new ProtocolError(response.status, "/api/photos/library");
      return (await response.json()) as Photo;
    },
    pendingPhotos: () => call<Photo[]>("/api/photos/pending"),
    approvePhoto: (name: string) =>
      post<Photo>(`/api/photos/${name}/approve`, {}),

    wallpaperUrl: (rev = 0) => `${base}/api/wallpaper${rev ? `?v=${rev}` : ""}`,
    hasWallpaper: async (): Promise<boolean> =>
      (await fetch(`${base}/api/wallpaper`, { method: "HEAD" })).ok,
    setWallpaper: async (file: File): Promise<void> => {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch(`${base}/api/wallpaper`, {
        method: "PUT",
        body: form,
      });
      if (!response.ok)
        throw new ProtocolError(response.status, "/api/wallpaper");
    },
    clearWallpaper: () => call<void>("/api/wallpaper", { method: "DELETE" }),

    setState: (body: Schema["StateRequest"]) =>
      post<void>("/api/control/state", body),

    listTimers: () => call<Timer[]>("/api/timers"),
    addTimer: (
      seconds: number,
      label: string,
      kind: "timer" | "alarm" = "timer",
      name: string | null = null,
    ) => post<Timer>("/api/timers", { seconds, label, kind, name }),
    updateTakeover: (change: Schema["TakeoverUpdate"]) =>
      call<Schema["Takeover"] | null>("/api/takeover", {
        method: "PATCH",
        body: JSON.stringify(change),
      }),
    clearTakeover: () => call<void>("/api/takeover", { method: "DELETE" }),
    cancelTimer: (id: string) =>
      call<void>(`/api/timers/${id}`, { method: "DELETE" }),

    /** Tell the server which photo/quote this screen just put up, so a voice
        assistant can answer "when was this taken?". Best-effort: never throws. */
    reportShowing: (card: "photo" | "quote", item: string) =>
      post<void>("/api/now-showing", { device_id: SCREEN, card, item }).catch(
        () => undefined,
      ),

    /** Tell the server how this screen draws itself (clock face, Pi mode, text
        scale) for the phone menu's live miniature. Best-effort: never throws. */
    reportLook: (look: ScreenLook) =>
      post<void>("/api/now-showing/look", {
        device_id: SCREEN,
        ...look,
      }).catch(() => undefined),

    /** Tell the server how one of this screen's animations ran (the Photo
        Clock's minute melt), so its smoothness on the kiosk can be checked
        from the server's log. Best-effort: never throws. */
    reportMotion: (motion: MotionReport) =>
      post<void>("/api/now-showing/motion", {
        device_id: SCREEN,
        ...motion,
      }).catch(() => undefined),

    /** Ask for this layout's Photo Clock as video (clock-render); what of
        it is ready to play. */
    askClockVideo: (spec: ClockVideoSpec) =>
      post<ClockVideoStatus>("/api/clock-video/screen", spec),
    clockVideoUrl: (job: string, minute: number) =>
      `${base}/api/clock-video/${job}/${minute}.mp4`,

    nowShowing: () => call<NowShowingView>("/api/now-showing"),

    getUpdateStatus: () => call<UpdateStatus>("/api/system/update"),
    checkForUpdates: () => post<UpdateStatus>("/api/system/update/check", {}),
    triggerUpdate: (pin?: string) =>
      call<UpdateStatus>("/api/control/update", {
        method: "POST",
        headers: pin ? { "x-control-pin": pin } : {},
      }),

    /** Subscribe to the live view model. Returns an unsubscribe function.
        EventSource retries a dropped stream by itself, but an error response
        (a proxy's 502 while it fails over) closes it for good: then this
        opens a new one, waiting 2 s, doubling up to 30 s, until a view
        arrives. Without it the kiosk sat on "Reconnecting…" until reloaded. */
    stream(handlers: StreamHandlers): () => void {
      let source: EventSource | null = null;
      let retry: ReturnType<typeof setTimeout> | undefined;
      let wait = STREAM_RETRY_MIN_MS;
      let stopped = false;
      const open = () => {
        source = new EventSource(`${base}/api/stream`);
        listen(source);
      };
      const listen = (es: EventSource) => {
        es.addEventListener("view", (event) => {
          wait = STREAM_RETRY_MIN_MS;
          handlers.onView(
            JSON.parse((event as MessageEvent<string>).data) as ViewModel,
          );
        });
        es.addEventListener("update_status", (event) => {
          try {
            handlers.onUpdateStatus?.(
              JSON.parse((event as MessageEvent<string>).data) as UpdateStatus,
            );
          } catch {
            // ignore parse errors
          }
        });
        es.addEventListener("pair_code", (event) => {
          try {
            handlers.onPairCode?.(
              JSON.parse((event as MessageEvent<string>).data) as PairCodeEvent,
            );
          } catch {
            // ignore parse errors
          }
        });
        es.addEventListener("voice_level", (event) => {
          try {
            handlers.onVoiceLevel?.(
              JSON.parse(
                (event as MessageEvent<string>).data,
              ) as VoiceLevelEvent,
            );
          } catch {
            // ignore parse errors
          }
        });
        es.onerror = (event) => {
          handlers.onError?.(event);
          if (stopped || es.readyState !== EventSource.CLOSED) return;
          clearTimeout(retry);
          retry = setTimeout(open, wait);
          wait = Math.min(wait * 2, STREAM_RETRY_MAX_MS);
        };
      };
      open();
      return () => {
        stopped = true;
        clearTimeout(retry);
        source?.close();
      };
    },
  };
}

export type Client = ReturnType<typeof createClient>;
