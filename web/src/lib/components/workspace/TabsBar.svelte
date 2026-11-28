<script lang="ts">
  import { tick } from 'svelte';
  import Icon from '../ui/Icon.svelte';
  import { dropTargetIndex } from '../../tabs';
  import { FAST, fadeOut, flyIn, reorder } from '../../motion';
  import { registerShortcut, shortcutLabel, shortcutTitle } from '../../shortcuts';
  import { workspace, type Tab } from '../../stores/workspace.svelte';

  let strip = $state<HTMLDivElement | null>(null);
  let dragId: string | null = $state(null);
  // Insertion slot, not a final index: 0 is "before the first tab", tabs.length is "after the last".
  let dropIndex: number | null = $state(null);
  /** Set when the press that may become a drag started on the close button. */
  let pressOnControl = false;

  function closeTab(event: MouseEvent, tab: Tab): void {
    event.stopPropagation();
    workspace.closeTab(tab.id);
  }

  function indexOf(id: string): number {
    return workspace.tabs.findIndex((tab) => tab.id === id);
  }

  function notePress(event: MouseEvent): void {
    const origin = event.target;
    pressOnControl = origin instanceof Element && origin.closest('[data-no-drag]') !== null;
  }

  function startDrag(event: DragEvent, tab: Tab): void {
    // Chromium resolves the drag source to the draggable wrapper even when the
    // press started on the close button, so that press is vetoed via the flag.
    if (pressOnControl) {
      pressOnControl = false;
      event.preventDefault();
      return;
    }

    dragId = tab.id;
    dropIndex = null;
    if (!event.dataTransfer) return;
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', tab.id);
  }

  function endDrag(): void {
    dragId = null;
    dropIndex = null;
  }

  function dragOver(event: DragEvent, index: number): void {
    if (dragId === null) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';

    const from = indexOf(dragId);
    if (from < 0) return;

    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const slot = event.clientX < rect.left + rect.width / 2 ? index : index + 1;
    // Hovering the dragged tab's own gap has nothing to do, so no line is drawn.
    dropIndex = dropTargetIndex(from, slot) === from ? null : slot;
  }

  function dragLeave(event: DragEvent): void {
    const next = event.relatedTarget as Node | null;
    // Moving between children of the same tab must not flicker the indicator.
    if (next && (event.currentTarget as HTMLElement).contains(next)) return;
    dropIndex = null;
  }

  function drop(event: DragEvent): void {
    event.preventDefault();
    const id = dragId;
    const slot = dropIndex;
    endDrag();
    if (id === null || slot === null) return;

    const from = indexOf(id);
    if (from < 0) return;
    workspace.moveTab(id, dropTargetIndex(from, slot));
  }

  function handleKeydown(event: KeyboardEvent, tab: Tab, index: number): void {
    // Plain Alt+Arrow switches tabs; reordering the focused one needs Shift.
    if (!event.altKey || !event.shiftKey) return;
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;

    // The strip owns Alt+Shift+Arrow here, including at both ends where the
    // browser would otherwise treat Alt+Left as "back".
    event.preventDefault();

    const target = event.key === 'ArrowLeft' ? index - 1 : index + 1;
    if (target < 0 || target >= workspace.tabs.length) return;

    workspace.moveTab(tab.id, target);
    workspace.setActiveTab(tab.id);
    void restoreFocus(tab.id);
  }

  /** Reordering moves the focused button in the DOM, and Chrome blurs moved nodes. */
  async function restoreFocus(id: string): Promise<void> {
    await tick();
    strip
      ?.querySelector<HTMLButtonElement>(`[role="tab"][data-tab-id="${CSS.escape(id)}"]`)
      ?.focus();
  }

  /** Reorders the open tab without needing it to be focused first. */
  function moveActiveBy(delta: number): void {
    const id = workspace.activeTabId;
    if (id === null) return;

    const from = indexOf(id);
    const to = from + delta;
    if (from < 0 || to < 0 || to >= workspace.tabs.length) return;
    workspace.moveTab(id, to);
  }

  $effect(() => {
    const offLeft = registerShortcut('moveTabLeft', () => moveActiveBy(-1));
    const offRight = registerShortcut('moveTabRight', () => moveActiveBy(1));
    return () => {
      offLeft();
      offRight();
    };
  });
</script>

<div
  role="tablist"
  aria-label="Open tabs"
  bind:this={strip}
  class="flex h-[38px] shrink-0 items-stretch overflow-x-auto border-b border-border bg-surface"
>
  {#each workspace.tabs as tab, index (tab.id)}
    {@const active = tab.id === workspace.activeTabId}
    <div
      role="presentation"
      draggable="true"
      animate:reorder
      in:flyIn={{ x: 0, y: -4, duration: FAST }}
      out:fadeOut
      class="relative flex shrink-0 items-stretch border-r border-border {active
        ? 'bg-bg [box-shadow:inset_0_2px_0_var(--accent)]'
        : ''}"
      class:opacity-40={dragId === tab.id}
      onmousedown={notePress}
      ondragstart={(event) => startDrag(event, tab)}
      ondragend={endDrag}
      ondragover={(event) => dragOver(event, index)}
      ondragleave={dragLeave}
      ondrop={drop}
    >
      {#if dropIndex === index}
        <span
          aria-hidden="true"
          class="pointer-events-none absolute inset-y-0 left-0 w-0.5 bg-accent"
        ></span>
      {/if}
      {#if dropIndex === workspace.tabs.length && index === workspace.tabs.length - 1}
        <span
          aria-hidden="true"
          class="pointer-events-none absolute inset-y-0 right-0 w-0.5 bg-accent"
        ></span>
      {/if}

      <button
        type="button"
        role="tab"
        aria-selected={active}
        data-tab-id={tab.id}
        title="{tab.title} · {shortcutLabel('moveTabLeft')}/{shortcutLabel(
          'moveTabRight',
        )} reorders, {shortcutLabel('closeTab')} closes"
        onclick={() => workspace.setActiveTab(tab.id)}
        onkeydown={(event) => handleKeydown(event, tab, index)}
        class="flex items-center gap-2 pl-3.5 pr-1 text-[13px] transition-colors {active
          ? 'font-medium text-text'
          : 'text-muted hover:text-text'}"
      >
        {#if tab.kind === 'query'}
          <span class="font-mono text-[11px] text-accent">SQL</span>
        {/if}
        <span class="max-w-[180px] truncate">{tab.title}</span>
      </button>
      <button
        type="button"
        draggable="false"
        data-no-drag
        aria-label="Close {tab.title}"
        title={shortcutTitle('closeTab', `Close ${tab.title}`)}
        onclick={(event) => closeTab(event, tab)}
        class="my-auto mr-2 ml-0.5 flex h-[20px] w-[20px] items-center justify-center rounded-[4px] text-muted transition-colors hover:bg-raised hover:text-text"
      >
        <Icon name="x" size={12} />
      </button>
    </div>
  {/each}

  <button
    type="button"
    aria-label="New query"
    title={shortcutTitle('newQuery', 'New query')}
    onclick={() => workspace.openQuery()}
    class="flex w-[38px] shrink-0 items-center justify-center text-muted transition-colors hover:bg-raised hover:text-text"
  >
    <Icon name="plus" size={14} />
  </button>
</div>
