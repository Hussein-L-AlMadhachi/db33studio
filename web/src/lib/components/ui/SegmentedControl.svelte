<script lang="ts">
  import type { SelectOption } from './types';

  interface Props {
    value?: string;
    options: SelectOption[];
    ariaLabel: string;
    size?: 'sm' | 'md';
    class?: string;
    onchange?: (value: string) => void;
  }

  let {
    value = $bindable(''),
    options,
    ariaLabel,
    size = 'md',
    class: className = '',
    onchange,
  }: Props = $props();

  const heights = { sm: 'h-[22px]', md: 'h-[26px]' };

  function select(next: string): void {
    value = next;
    onchange?.(next);
  }
</script>

<div
  role="group"
  aria-label={ariaLabel}
  class="inline-flex gap-0.5 rounded-card border border-border bg-surface p-[3px] {className}"
>
  {#each options as option (option.value)}
    <button
      type="button"
      aria-pressed={value === option.value}
      title={option.title}
      onclick={() => select(option.value)}
      class="rounded-[5px] px-3 text-[12.5px] font-medium transition-colors {heights[
        size
      ]} {value === option.value
        ? 'bg-accent-bg text-accent'
        : 'text-muted hover:bg-raised hover:text-text'}"
    >
      {option.label}
    </button>
  {/each}
</div>
