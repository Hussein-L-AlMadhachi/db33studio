<script lang="ts">
  import type { Snippet } from 'svelte';
  import { fadeIn, fadeOut, popIn } from '../../motion';
  import IconButton from './IconButton.svelte';

  interface Props {
    open?: boolean;
    title: string;
    width?: number;
    children?: Snippet;
    footer?: Snippet;
    onClose?: () => void;
  }

  let {
    open = $bindable(false),
    title,
    width = 460,
    children,
    footer,
    onClose,
  }: Props = $props();

  let panel = $state<HTMLDivElement | null>(null);
  let body = $state<HTMLDivElement | null>(null);

  function close(): void {
    open = false;
    onClose?.();
  }

  $effect(() => {
    if (!open) return;

    const previous = document.activeElement as HTMLElement | null;
    const onKeydown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        close();
      }
    };
    document.addEventListener('keydown', onKeydown);

    const frame = requestAnimationFrame(() => {
      const selector =
        'input:not([type="hidden"]), select, textarea, button, [href], [tabindex]:not([tabindex="-1"])';
      const target = body?.querySelector<HTMLElement>(selector) ?? panel?.querySelector<HTMLElement>(selector);
      target?.focus();
    });

    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener('keydown', onKeydown);
      previous?.focus();
    };
  });
</script>

{#if open}
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div
    class="fixed inset-0 z-50 flex items-center justify-center bg-scrim p-4"
    in:fadeIn
    out:fadeOut
    onclick={(event) => {
      if (event.target === event.currentTarget) close();
    }}
  >
    <div
      bind:this={panel}
      role="dialog"
      aria-modal="true"
      aria-label={title}
      style="width: {width}px"
      class="max-h-full w-full overflow-auto rounded-section border border-border bg-surface shadow-2xl"
      in:popIn={{ start: 0.97 }}
      out:fadeOut
    >
      <header
        class="flex items-center justify-between gap-3 border-b border-border px-4 py-3"
      >
        <h2 class="text-[14px] font-semibold text-text">{title}</h2>
        <IconButton ariaLabel="Close dialog" icon="x" size="sm" title="Close (Esc)" onclick={close} />
      </header>
      <div bind:this={body} class="px-4 py-3.5">{@render children?.()}</div>
      {#if footer}
        <footer
          class="flex items-center justify-end gap-2 border-t border-border px-4 py-3"
        >
          {@render footer()}
        </footer>
      {/if}
    </div>
  </div>
{/if}
