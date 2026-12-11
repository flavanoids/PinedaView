// SPDX-License-Identifier: Apache-2.0
import type { VoiceLevelEvent, components } from "@pineda-web/protocol";
import { render } from "@testing-library/svelte";
import { beforeAll, describe, expect, it, vi } from "vitest";

import VoiceTrainingTakeover from "./VoiceTrainingTakeover.svelte";

type Takeover = components["schemas"]["Takeover"];
type Step = components["schemas"]["VoiceStep"];

const SPOTS: Step["spots"] = [
  {
    label: "Arm's length",
    hint: "Close",
    total: 4,
    wakes: 3,
    done: 4,
    state: "done",
  },
  {
    label: "10 feet away",
    hint: "Three big steps back",
    total: 4,
    wakes: 3,
    done: 1,
    state: "now",
  },
  {
    label: "Across the room",
    hint: "Where you call from",
    total: 4,
    wakes: 3,
    done: 0,
    state: "next",
  },
];

function voice(step: Partial<Step> = {}, lang: "en" | "es" = "en"): Takeover {
  return {
    card: {
      kind: "voice_training",
      name: "Alex",
      lang,
      step: {
        id: "a1",
        stage: "wake",
        spot: 1,
        spots: SPOTS,
        prompt: "Alexa",
        sub: "",
        result: [],
        qr: "",
        recording: false,
        ...step,
      },
    },
    shown_at: "2026-12-04T18:00:00Z",
    expires_at: new Date(Date.now() + 600_000).toISOString(),
  };
}

function fill(el: HTMLElement): string {
  return (el.querySelector(".fillword") as HTMLElement).style.getPropertyValue(
    "--fill",
  );
}

describe("VoiceTrainingTakeover", () => {
  beforeAll(() => {
    // Svelte's fade runs on the Web Animations API, which jsdom lacks.
    Element.prototype.animate ??= function () {
      const a = {
        cancel() {},
        finished: Promise.resolve(),
        onfinish: null as null | (() => void),
      };
      queueMicrotask(() => a.onfinish?.());
      return a as unknown as Animation;
    };
  });

  it("waits for the beep, then fills as the mic hears speech", async () => {
    const { container, getByText, rerender } = render(VoiceTrainingTakeover, {
      takeover: voice(),
      level: null,
    });
    getByText("Learning Alex's voice");
    getByText("7 recordings left");
    getByText("Wait for the beep,");
    expect(fill(container)).toBe("0");

    const level: VoiceLevelEvent = { step: "a1", level: 0.5, voiced_s: 0.275 };
    await rerender({ takeover: voice(), level });
    getByText("Listening.");
    expect(Number(fill(container))).toBeCloseTo(0.5, 2);

    // Another step's level is ignored.
    await rerender({ takeover: voice(), level: { step: "zz", voiced_s: 9 } });
    expect(fill(container)).toBe("0");

    await rerender({
      takeover: voice(),
      level: { step: "a1", done: true, woke: true },
    });
    getByText("Got it.");
    expect(fill(container)).toBe("1");
    expect(container.querySelectorAll(".dots i.ok")).toHaveLength(5);
  });

  it("shows where to go, the question, and the result", async () => {
    const { getByText, rerender } = render(VoiceTrainingTakeover, {
      takeover: voice({
        id: "",
        stage: "move",
        prompt: "Across the room",
        sub: 'Say "ready".',
      }),
      level: null,
    });
    getByText("Across the room", { selector: ".big" });
    await rerender({
      takeover: voice({
        id: "",
        stage: "setup",
        prompt: "English, Spanish, or both?",
        spots: [],
      }),
      level: null,
    });
    getByText("English, Spanish, or both?");
    getByText("Getting set up");
    await rerender({
      takeover: voice({
        id: "",
        stage: "done",
        result: [{ label: "Across the room", heard: 2, tried: 3 }],
      }),
      level: null,
    });
    getByText("Antigua knows your voice now");
    getByText("Heard 2 of 3");
  });

  it("speaks Spanish when the session does", async () => {
    const { getByText, rerender } = render(VoiceTrainingTakeover, {
      takeover: voice({}, "es"),
      level: null,
    });
    getByText("Aprendiendo la voz de Alex");
    getByText("Faltan 7 grabaciones");
    getByText("Espera el bip,");
    await rerender({
      takeover: voice(
        {
          id: "",
          stage: "done",
          result: [{ label: "Across the room", heard: 2, tried: 3 }],
        },
        "es",
      ),
      level: null,
    });
    getByText("Antigua ya conoce tu voz");
    getByText("Oí 2 de 3");
  });
  it("shows the QR for train my voice, then the take", async () => {
    const { container, getByText, rerender } = render(VoiceTrainingTakeover, {
      takeover: voice({
        id: "",
        stage: "scan",
        spots: [],
        prompt: "Train my voice",
        sub: "Scan with your phone",
        qr: "http://192.168.1.10:9395/rec/abcDEF123456",
      }),
      level: null,
    });
    getByText("Scan with your phone");
    expect(container.querySelector("header")).toBeNull(); // title shown once
    await vi.waitFor(() =>
      expect(container.querySelector(".qr svg")).not.toBeNull(),
    );
    await rerender({
      takeover: voice({
        id: "",
        stage: "take",
        spots: [],
        prompt: "Recording Alex's voice",
        sub: "Passage 2 of 18.",
        recording: true,
      }),
      level: null,
    });
    getByText("Recording Alex's voice");
    getByText("Mic is recording");
    expect(container.querySelector(".tally.on")).not.toBeNull();
  });
});
