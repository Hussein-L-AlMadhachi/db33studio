<script lang="ts">
  import Icon from './Icon.svelte';
  import type { SelectOption } from './types';

  interface Props {
    value?: string;
    options: SelectOption[];
    id?: string;
    ariaLabel?: string;
    disabled?: boolean;
    mono?: boolean;
    class?: string;
  }

  let {
    value = $bindable(''),
    options,
    id,
    ariaLabel,
    disabled = false,
    mono = false,
    class: className = '',
  }: Props = $props();
</script>

<div class="relative {className}">
  <select
    {id}
    {disabled}
    bind:value
    aria-label={ariaLabel}
    class="h-[30px] w-full appearance-none rounded-control border border-border bg-bg pl-2.5 pr-7 text-text transition-colors focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-60 {mono
      ? 'mono'
      : ''}"
  >
    {#each options as option (option.value)}
      <option value={option.value}>{option.label}</option>
    {/each}
  </select>
  <Icon
    name="chevron-down"
    size={12}
    class="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-muted"
  />
</div>
