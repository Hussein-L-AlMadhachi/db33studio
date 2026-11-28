<script lang="ts">
  import type { Snippet } from 'svelte';

  interface Props {
    title: string;
    count: number;
    children?: Snippet;
  }

  let { title, count, children }: Props = $props();
</script>

{#if count > 0}
  <section>
    <h2
      class="px-2 pb-1.5 pt-2.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-muted"
    >
      {title} · {count}
    </h2>
    {@render children?.()}
  </section>
{/if}
