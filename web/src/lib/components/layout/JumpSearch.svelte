<script lang="ts">
  import Badge from '../ui/Badge.svelte';
  import Input from '../ui/Input.svelte';
  import Modal from '../ui/Modal.svelte';
  import { fadeIn, reorder } from '../../motion';
  import { catalog, type CatalogTable } from '../../stores/catalog.svelte';
  import { workspace } from '../../stores/workspace.svelte';

  interface Props {
    open?: boolean;
  }

  const MAX_RESULTS = 40;

  let { open = $bindable(false) }: Props = $props();

  let query = $state('');
  let activeIndex = $state(0);
  let listElement = $state<HTMLUListElement | null>(null);

  const results = $derived.by((): CatalogTable[] => {
    const needle = query.trim().toLowerCase();
    const entries = catalog.tables;
    if (needle.length === 0) return entries.slice(0, MAX_RESULTS);
    return entries
      .filter((entry) =>
        `${entry.schema}.${entry.name}`.toLowerCase().includes(needle),
      )
      .slice(0, MAX_RESULTS);
  });

  // Reopening always starts from a clean query and the first match.
  $effect(() => {
    if (open) {
      query = '';
      activeIndex = 0;
    }
  });

  // A new query invalidates the highlighted row.
  $effect(() => {
    void query;
    activeIndex = 0;
  });

  // Keep the highlighted row visible while arrowing through the list.
  $effect(() => {
    const row = listElement?.querySelectorAll('li > button')[activeIndex];
    row?.scrollIntoView({ block: 'nearest' });
  });

  function select(entry: CatalogTable): void {
    workspace.openTable(entry.schema, entry.name);
    open = false;
  }

  function onKeydown(event: KeyboardEvent): void {
    if (results.length === 0) return;

    if (event.key === 'ArrowDown') {
      event.preventDefault();
      activeIndex = (activeIndex + 1) % results.length;
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      activeIndex = (activeIndex - 1 + results.length) % results.length;
    } else if (event.key === 'Enter') {
      event.preventDefault();
      select(results[Math.min(activeIndex, results.length - 1)]);
    }
  }
</script>

<Modal title="Jump to" width={520} bind:open>
  <Input
    bind:value={query}
    ariaLabel="Jump to table, column, index"
    placeholder="Jump to table, column, index..."
    {onKeydown}
  />

  <div class="mt-2 max-h-[320px] overflow-y-auto" aria-live="polite">
    {#if results.length === 0}
      <p class="px-2 py-8 text-center text-[12px] text-muted" in:fadeIn>No matches</p>
    {:else}
      <ul bind:this={listElement} aria-label="Matching tables and views">
        {#each results as entry, index (entry.schema + '.' + entry.name)}
          <li animate:reorder>
            <button
              type="button"
              onclick={() => select(entry)}
              onmouseenter={() => (activeIndex = index)}
              class="flex h-[30px] w-full items-center gap-2 rounded-control px-2 text-left transition-colors {index ===
              activeIndex
                ? 'bg-accent-bg text-accent'
                : 'text-text hover:bg-raised'}"
            >
              <span class="font-mono flex-1 truncate text-[12.5px]">
                {entry.schema}.{entry.name}
              </span>
              <Badge tone="muted">{entry.kind}</Badge>
            </button>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
</Modal>
