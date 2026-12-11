<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  interface Props {
    brightness: number;
    blackout: boolean;
  }
  let { brightness, blackout }: Props = $props();

  const dim = $derived(blackout ? 0.97 : Math.max(0, 1 - brightness));
</script>

{#if dim > 0}
  <div class="dim" style:opacity={dim} aria-hidden="true"></div>
{/if}

<style>
  .dim {
    position: fixed;
    inset: 0;
    background: #000;
    pointer-events: none;
    transition: opacity var(--dur-mid) linear;
    z-index: 25;
  }
</style>
