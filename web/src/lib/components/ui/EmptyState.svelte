<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from './Icon.svelte';
  import type { IconName } from './icons';

  interface Props {
    icon: IconName;
    title: string;
    description?: string;
    action?: Snippet;
    class?: string;
  }

  let { icon, title, description, action, class: className = '' }: Props = $props();
</script>

<div
  class="flex flex-col items-center justify-center gap-2 px-6 py-10 text-center {className}"
>
  <span
    class="mb-1 flex h-10 w-10 items-center justify-center rounded-card border border-border bg-raised text-muted"
  >
    <Icon name={icon} size={20} />
  </span>
  <p class="text-[13px] font-medium text-text">{title}</p>
  {#if description}
    <p class="max-w-[340px] text-[12px] leading-relaxed text-muted">{description}</p>
  {/if}
  {#if action}
    <div class="mt-2">{@render action()}</div>
  {/if}
</div>
