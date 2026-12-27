<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  import { fade } from "svelte/transition";
  import QRCode from "qrcode";
  import type { VoiceLevelEvent, components } from "@pineda-web/protocol";

  type Takeover = components["schemas"]["Takeover"];
  type Voice = components["schemas"]["VoiceTrainingTakeover"];

  interface Props {
    takeover: Takeover;
    /** The kitchen mic while a step records (connection.voiceLevel). */
    level: VoiceLevelEvent | null;
  }
  let { takeover, level }: Props = $props();

  const card = $derived(takeover.card as Voice);
  // The screen's own words, in the session's language (Antigua sends the
  // prompts, questions and spot names already translated).
  const WORDS = {
    en: {
      learning: (n: string) => `Learning ${n}'s voice`,
      learningNew: "Learning a new voice",
      finished: "Finished",
      paused: "Paused",
      settingUp: "Getting set up",
      lastOne: "Last one",
      left: (n: number) => `${n} recordings left`,
      gotIt: "Got it.",
      listening: "Listening.",
      fills: "The words fill as Antigua hears you.",
      waitBeep: "Wait for the beep,",
      thenRead: "then read it out loud.",
      thenSay: "then say it once.",
      knows: "Antigua knows your voice now",
      toCheck: "To check, say",
      whoAmI: '"Alexa, who am I?"',
      heardOf: (h: number, n: number) => `Heard ${h} of ${n}`,
      done: "Done",
      recorded: (d: number, n: number) => `${d} of ${n} recorded`,
      train: "Train my voice",
      micLive: "Mic is recording",
      micReady: "Ready for the next one",
    },
    es: {
      learning: (n: string) => `Aprendiendo la voz de ${n}`,
      learningNew: "Aprendiendo una voz nueva",
      finished: "Terminado",
      paused: "En pausa",
      settingUp: "Preparando",
      lastOne: "La última",
      left: (n: number) => `Faltan ${n} grabaciones`,
      gotIt: "¡Listo!",
      listening: "Escuchando.",
      fills: "Las palabras se llenan mientras Antigua te oye.",
      waitBeep: "Espera el bip,",
      thenRead: "y luego léelo en voz alta.",
      thenSay: "y luego dilo una vez.",
      knows: "Antigua ya conoce tu voz",
      toCheck: "Para comprobarlo, di",
      whoAmI: "«Alexa, ¿quién soy?»",
      heardOf: (h: number, n: number) => `Oí ${h} de ${n}`,
      done: "Listo",
      recorded: (d: number, n: number) => `${d} de ${n} grabadas`,
      train: "Entrena mi voz",
      micLive: "El micrófono está grabando",
      micReady: "Listo para el siguiente",
    },
  } as const;
  const w = $derived(WORDS[card.lang === "es" ? "es" : "en"]);
  const step = $derived(card.step);
  const spots = $derived(step.spots ?? []);

  // Speech it takes to fill the word: about one "Alexa", or most of a sentence.
  const FULL_S = { wake: 0.55, sentence: 1.8 } as const;

  const live = $derived(
    level && step.id && level.step === step.id ? level : null,
  );
  const recording = $derived(live !== null && !live.done);
  const heard = $derived(live?.done === true);
  const fill = $derived.by(() => {
    if (step.stage !== "wake" && step.stage !== "sentence") return 0;
    if (heard) return 1;
    if (!live) return 0;
    return Math.min(1, (live.voiced_s ?? 0) / FULL_S[step.stage]);
  });

  // "Train my voice": the QR for the phone page, then the take in progress.
  const cloning = $derived(step.stage === "scan" || step.stage === "take");
  let qrSvg = $state("");
  $effect(() => {
    const url = step.stage === "scan" ? (step.qr ?? "") : "";
    if (!url) {
      qrSvg = "";
      return;
    }
    let live = true;
    void QRCode.toString(url, {
      type: "svg",
      margin: 2,
      errorCorrectionLevel: "M",
    }).then((svg) => {
      if (live) qrSvg = svg;
    });
    return () => {
      live = false;
    };
  });

  const title = $derived(
    cloning ? w.train : card.name ? w.learning(card.name) : w.learningNew,
  );
  const status = $derived.by(() => {
    if (step.stage === "scan") return "";
    if (step.stage === "take") return step.recording ? w.micLive : w.micReady;
    if (step.stage === "done") return w.finished;
    if (step.stage === "stopped") return w.paused;
    const total = spots.reduce((n, s) => n + s.total, 0);
    const done = spots.reduce((n, s) => n + s.done, 0);
    if (!total) return w.settingUp;
    const left = total - done;
    return left <= 1 ? w.lastOne : w.left(left);
  });
  const hint = $derived.by(() => {
    if (step.stage === "wake" || step.stage === "sentence") {
      if (heard) return { lead: w.gotIt, rest: "" };
      if (recording) return { lead: w.listening, rest: w.fills };
      return {
        lead: w.waitBeep,
        rest: step.stage === "sentence" ? w.thenRead : w.thenSay,
      };
    }
    return { lead: "", rest: step.sub };
  });
  const result = $derived(
    new Map((step.result ?? []).map((r) => [r.label, r])),
  );
</script>

<section
  class="voice"
  class:done={step.stage === "done"}
  aria-live="polite"
  in:fade={{ duration: 260 }}
  out:fade={{ duration: 200 }}
>
  <!-- The QR screen's own title already says it: no header above it. -->
  {#if step.stage !== "scan"}
    <header>
      <b>{title}</b>
      <span>{status}</span>
    </header>
  {/if}

  <div class="stage">
    {#key step.id + step.stage}
      <div class="center" in:fade={{ duration: 220 }}>
        {#if step.stage === "wake" || step.stage === "sentence"}
          <p
            class="fillword"
            class:sentence={step.stage === "sentence"}
            class:heard
            style:--fill={fill}
          >
            <span class="outline">{step.prompt}</span>
            <span class="ink" aria-hidden="true">{step.prompt}</span>
          </p>
          <p class="hint">
            {#if hint.lead}<b>{hint.lead}</b>{/if}
            {hint.rest}
          </p>
        {:else if step.stage === "scan"}
          <div class="scan">
            <div class="qr" aria-hidden="true">
              <!-- eslint-disable-next-line svelte/no-at-html-tags -- qrcode lib output, not user input -->
              {@html qrSvg}
            </div>
            <div class="scantext">
              <p class="big">{step.prompt}</p>
              {#if step.sub}<p class="hint">{step.sub}</p>{/if}
            </div>
          </div>
        {:else if step.stage === "take"}
          <span class="tally" class:on={step.recording} aria-hidden="true"
          ></span>
          <p class="big">{step.prompt}</p>
          {#if step.sub}<p class="hint">{step.sub}</p>{/if}
        {:else if step.stage === "done"}
          <p class="big">{w.knows}</p>
          <p class="hint">
            {w.toCheck} <b>{w.whoAmI}</b>
          </p>
        {:else}
          <p class="big" class:question={step.stage === "setup"}>
            {step.prompt}
          </p>
          {#if hint.rest}<p class="hint">{hint.rest}</p>{/if}
        {/if}
      </div>
    {/key}
  </div>

  {#if spots.length}
    <ol class="rail">
      {#each spots as spot, i (spot.label)}
        {@const r = result.get(spot.label)}
        <li class="spot {spot.state}">
          <h3>{spot.label}</h3>
          <p>
            {#if r}
              {w.heardOf(r.heard, r.tried)}
            {:else if spot.state === "done"}
              {w.done}
            {:else}
              {spot.hint}
            {/if}
          </p>
          <div
            class="dots"
            role="img"
            aria-label={w.recorded(spot.done, spot.total)}
          >
            {#each Array.from({ length: spot.total }, (_, k) => k) as k (k)}
              <i
                class:ok={k < spot.done}
                class:now={k === spot.done &&
                  i === step.spot &&
                  (step.stage === "wake" || step.stage === "sentence")}
              ></i>
            {/each}
          </div>
        </li>
      {/each}
    </ol>
  {/if}
</section>

<style>
  .voice {
    --ok: var(--accent-teal);
    --faint: color-mix(in srgb, var(--on-stage) 28%, transparent);
    position: fixed;
    inset: 0;
    z-index: 20;
    display: flex;
    flex-direction: column;
    padding: calc(var(--space-5) + var(--frame-y, 0px))
      calc(var(--space-5) + var(--frame-x, 0px));
    background: var(--stage);
    color: var(--on-stage);
    overflow: hidden;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: var(--space-3);
    font-size: var(--type-md);
  }
  header b {
    font-weight: var(--weight-label);
  }
  header span {
    color: var(--on-stage-soft);
  }
  .stage {
    flex: 1;
    display: grid;
    place-items: center;
    min-height: 0;
  }
  .center {
    grid-area: 1 / 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    gap: var(--space-4);
    max-width: 100%;
  }

  /* The one thing that moves: the words fill with the accent as the mic
     hears speech, left to right, and turn sage once the clip is in. */
  .fillword {
    position: relative;
    margin: 0;
    font-size: min(20vw, 34vh);
    font-weight: 800;
    letter-spacing: -0.02em;
    line-height: 1;
  }
  .fillword.sentence {
    font-size: min(6.4vw, 11vh);
    font-weight: 700;
    line-height: 1.12;
    max-width: 22ch;
    text-wrap: balance;
  }
  /* A faint solid word, not an outline: text-stroke on the variable font
     draws its overlapping contours (the A's crossbar) as stray lines. */
  .outline {
    color: color-mix(in srgb, var(--on-stage) 14%, transparent);
  }
  /* A sentence has to be read before it's said. */
  .sentence .outline {
    color: color-mix(in srgb, var(--on-stage) 48%, transparent);
  }
  .ink {
    position: absolute;
    inset: 0;
    color: var(--accent);
    clip-path: inset(0 calc((1 - var(--fill)) * 100%) 0 0);
    transition:
      clip-path 120ms linear,
      color 260ms ease;
  }
  .heard .ink {
    color: var(--ok);
  }
  .big {
    margin: 0;
    font-family: var(--font-display);
    font-size: min(7vw, 12vh);
    font-weight: var(--weight-display);
    line-height: 1.08;
    max-width: 20ch;
    text-wrap: balance;
  }
  .big.question {
    font-size: min(5.6vw, 10vh);
  }
  .hint {
    margin: 0;
    font-size: var(--type-md);
    color: var(--on-stage-soft);
    max-width: 40ch;
  }
  .hint b {
    color: var(--on-stage);
    font-weight: var(--weight-label);
  }

  /* "Train my voice": the QR is read from across the kitchen, so it's big
     and on white whatever the theme. */
  .scan {
    display: flex;
    align-items: center;
    gap: calc(var(--space-5) * 1.6);
    text-align: left;
  }
  .qr {
    flex: none;
    width: min(38vw, 62vh);
    aspect-ratio: 1;
    background: #fff;
    border-radius: var(--radius-card);
    padding: var(--space-3);
  }
  .qr :global(svg) {
    display: block;
    width: 100%;
    height: 100%;
  }
  .scantext {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
  }
  /* The mic's tally light: amber and breathing while it records. */
  .tally {
    width: 2.4em;
    height: 2.4em;
    border-radius: 50%;
    border: 0.3em solid var(--accent);
    font-size: var(--type-md);
  }
  .tally.on {
    background: var(--accent);
    animation: breathe 1.6s ease-in-out infinite;
  }
  @keyframes breathe {
    50% {
      box-shadow: 0 0 0 0.7em color-mix(in srgb, var(--accent) 25%, transparent);
    }
  }

  .rail {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--space-5);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .spot {
    border-top: 6px solid var(--faint);
    padding-top: var(--space-3);
  }
  .spot.now {
    border-color: var(--accent);
  }
  .spot.done {
    border-color: var(--ok);
  }
  .spot h3 {
    margin: 0;
    font-size: var(--type-md);
    font-weight: var(--weight-label);
  }
  .spot p {
    margin: var(--space-1) 0 0;
    font-size: var(--type-sm);
    color: var(--on-stage-soft);
  }
  .dots {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    margin-top: var(--space-2);
  }
  .dots i {
    width: 1.1em;
    height: 1.1em;
    border-radius: 50%;
    border: 0.16em solid var(--faint);
    font-size: var(--type-md);
  }
  .dots i.ok {
    background: var(--ok);
    border-color: var(--ok);
  }
  .dots i.now {
    border-color: var(--accent);
    background: color-mix(in srgb, var(--accent) 40%, transparent);
  }

  @media (orientation: portrait) {
    .scan {
      flex-direction: column;
      text-align: center;
    }
    .qr {
      width: min(70vw, 40vh);
    }
    .rail {
      grid-template-columns: minmax(0, 1fr);
      gap: var(--space-3);
    }
    .fillword {
      font-size: min(24vw, 20vh);
    }
    .fillword.sentence {
      font-size: min(9vw, 7vh);
    }
  }
  :global(:root[data-reduce-motion="true"]) .ink {
    transition: none;
  }
  :global(:root[data-reduce-motion="true"]) .tally.on {
    animation: none;
  }
  @media (prefers-reduced-motion: reduce) {
    .ink {
      transition: none;
    }
    .tally.on {
      animation: none;
    }
  }
</style>
