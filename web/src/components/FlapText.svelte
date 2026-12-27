<!-- SPDX-License-Identifier: Apache-2.0 -->
<!--
  Text that flips in letter by letter (marquee.css). Letters stay grouped by
  word so lines still break between words; long text flips faster so the
  whole line lands in about 0.6 s.
-->
<script lang="ts">
  interface Props {
    text: string;
    /** When the first letter starts, in ms. */
    start?: number;
  }
  let { text, start = 0 }: Props = $props();

  const words = $derived(text.split(" "));
  const step = $derived(Math.min(45, 600 / Math.max(1, text.length)));
  const offsets = $derived(
    words.reduce<number[]>((acc, _w, i) => {
      acc.push(i === 0 ? 0 : acc[i - 1]! + words[i - 1]!.length + 1);
      return acc;
    }, []),
  );
</script>

<span class="flap" aria-label={text}
  >{#each words as w, i (i)}{#if i > 0}{" "}{/if}<span
      class="word"
      aria-hidden="true"
      >{#each [...w] as c, j (j)}<span
          class="mq-flap"
          style:--d={`${Math.round(start + (offsets[i]! + j) * step)}ms`}
          >{c}</span
        >{/each}</span
    >{/each}</span
>

<style>
  .word {
    display: inline-block;
    white-space: nowrap;
  }
  .word > span {
    display: inline-block;
  }
</style>
