<script lang="ts">
  import type { Snippet } from 'svelte';
  import type { BadgeTone } from './types';

  interface Props {
    tone?: BadgeTone;
    label?: string;
    children?: Snippet;
    class?: string;
  }

  let { tone = 'muted', label, children, class: className = '' }: Props = $props();

  const tones: Record<BadgeTone, string> = {
    pk: 'border-pk text-pk',
    fk: 'border-fk text-fk',
    accent: 'border-accent text-accent',
    muted: 'border-border text-muted',
    ok: 'border-ok text-ok',
    warn: 'border-warn text-warn',
    bad: 'border-bad text-bad',
  };
</script>

<span
  class="inline-flex items-center gap-1 rounded-[3px] border px-1 py-px font-mono text-[10px] font-medium uppercase leading-[14px] {tones[
    tone
  ]} {className}"
>
  {label}{@render children?.()}
</span>
