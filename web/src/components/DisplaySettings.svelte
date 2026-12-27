<!-- SPDX-License-Identifier: Apache-2.0 -->
<script lang="ts">
  import { useSettings } from "../lib/settings.svelte";
  import Field from "./settings/Field.svelte";
  import Group from "./settings/Group.svelte";
  import Switch from "./settings/Switch.svelte";

  // The one display (DECISIONS 0047): its name and whether it can be changed
  // by touch. Any other browser that opens the dashboard just mirrors it.
  const settings = useSettings();
</script>

{#if settings.display}
  {@const display = settings.display}
  <Group
    title="Display"
    description="Any other browser that opens {location.origin} shows the same display."
  >
    <Field label="Name" hint="What the phone menu calls it.">
      {#snippet children(id)}
        <input
          {id}
          class="name"
          value={display.name}
          onchange={(e) => {
            const name = e.currentTarget.value.trim();
            if (name) void settings.saveDisplay({ name });
          }}
        />
      {/snippet}
    </Field>
    <Field
      label="Settings button"
      hint="Show the ⚙ button so it can be changed by touch."
    >
      {#snippet children(id)}
        <Switch
          {id}
          checked={!display.locked}
          onchange={(on) => settings.saveDisplay({ locked: !on })}
        />
      {/snippet}
    </Field>
  </Group>
{/if}

<style>
  .name {
    font: inherit;
    min-width: 0;
    width: 12em;
  }
</style>
