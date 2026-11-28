<script lang="ts">
  import IconButton from './IconButton.svelte';
  import { fadeOut, flyIn, reorder } from '../../motion';
  import { toast, type ToastKind } from '../../stores/toast.svelte';

  const dots: Record<ToastKind, string> = {
    info: 'bg-accent',
    ok: 'bg-ok',
    error: 'bg-bad',
  };
</script>

<div
  class="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[320px] max-w-[calc(100vw-32px)] flex-col gap-2"
  aria-live="polite"
>
  {#each toast.items as item (item.id)}
    <div
      animate:reorder
      in:flyIn={{ x: 16, y: 0 }}
      out:fadeOut
      class="pointer-events-auto flex items-start gap-2 rounded-card border border-border bg-surface px-3 py-2 shadow-xl"
      role={item.kind === 'error' ? 'alert' : 'status'}
    >
      <span class="mt-[5px] h-2 w-2 shrink-0 rounded-full {dots[item.kind]}"></span>
      <p class="flex-1 text-[12.5px] leading-snug text-text">{item.message}</p>
      <IconButton
        ariaLabel="Dismiss notification"
        icon="x"
        size="sm"
        onclick={() => toast.dismiss(item.id)}
      />
    </div>
  {/each}
</div>
