<script lang="ts">
  import type { Engine } from '../../api/types';
  import { ENGINE_OPTIONS } from './engines';

  interface Props {
    value: Engine;
    onChange: (engine: Engine) => void;
  }

  let { value, onChange }: Props = $props();
</script>

<div
  role="radiogroup"
  aria-label="Engine"
  class="grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-2.5"
>
  {#each ENGINE_OPTIONS as option (option.engine)}
    {@const selected = option.engine === value}
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onclick={() => onChange(option.engine)}
      class="flex flex-col items-start gap-2.5 rounded-section border-[1.5px] p-3.5 text-left transition-colors {selected
        ? 'border-accent bg-accent-bg'
        : 'border-border bg-surface hover:border-faint'}"
    >
      <span
        class="mono flex h-[34px] w-[34px] items-center justify-center rounded-card bg-raised text-[12px] font-medium {selected
          ? 'text-accent'
          : 'text-muted'}"
      >
        {option.code}
      </span>
      <span class="text-[13px] font-semibold text-text">{option.label}</span>
      <span class="text-[11.5px] leading-none text-muted">{option.hint}</span>
    </button>
  {/each}
</div>
