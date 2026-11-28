<script lang="ts">
  import type { Snippet } from 'svelte';
  import { FAST, fadeOut, flyIn } from '../../motion';

  interface Props {
    label: string;
    id?: string;
    hint?: string;
    error?: string | null;
    class?: string;
    children?: Snippet;
  }

  let { label, id, hint, error, class: className = '', children }: Props = $props();
</script>

<div class="flex flex-col gap-1.5 {className}">
  <label for={id} class="text-[12px] font-medium text-muted">{label}</label>
  {@render children?.()}
  {#if error}
    <p
      class="text-[11.5px] leading-snug text-bad"
      role="alert"
      in:flyIn={{ y: -2, duration: FAST }}
      out:fadeOut
    >{error}</p>
  {:else if hint}
    <p class="text-[11.5px] leading-snug text-faint">{hint}</p>
  {/if}
</div>
