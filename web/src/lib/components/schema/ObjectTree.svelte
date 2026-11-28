<script lang="ts">
  import Button from '../ui/Button.svelte';
  import Icon from '../ui/Icon.svelte';
  import IconButton from '../ui/IconButton.svelte';
  import Input from '../ui/Input.svelte';
  import Select from '../ui/Select.svelte';
  import TreeSection from './TreeSection.svelte';
  import type { Connection } from '../../api/types';
  import { formatNumber } from '../../format';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import { catalog } from '../../stores/catalog.svelte';
  import { workspace } from '../../stores/workspace.svelte';

  interface Props {
    connection: Connection | null;
  }

  let { connection }: Props = $props();

  let schemaName = $state('');
  let filter = $state('');

  const tree = $derived(catalog.tree);
  const schema = $derived(
    tree?.schemas.find((candidate) => candidate.name === schemaName) ??
      tree?.schemas[0] ??
      null,
  );
  const databaseLabel = $derived(
    tree?.database ?? connection?.database ?? 'database',
  );
  const databaseOptions = $derived([
    { value: databaseLabel, label: databaseLabel },
  ]);
  const schemaOptions = $derived.by(() => {
    const names = (tree?.schemas ?? []).map((candidate) => ({
      value: candidate.name,
      label: candidate.name,
    }));
    // A select with zero options renders as a blank box; show a placeholder
    // while the tree is loading or after it failed.
    return names.length > 0 ? names : [{ value: '', label: '\u2014' }];
  });

  const needle = $derived(filter.trim().toLowerCase());
  const tables = $derived(
    (schema?.tables ?? []).filter(
      (table) =>
        table.kind === 'table' && table.name.toLowerCase().includes(needle),
    ),
  );
  const views = $derived(
    (schema?.tables ?? []).filter(
      (table) =>
        table.kind === 'view' && table.name.toLowerCase().includes(needle),
    ),
  );
  const enums = $derived(
    (schema?.enums ?? []).filter((item) =>
      item.name.toLowerCase().includes(needle),
    ),
  );

  const isEmpty = $derived(
    schema === null ||
      (tables.length === 0 && views.length === 0 && enums.length === 0),
  );

  // A tree load or a connection switch can invalidate the selected schema.
  $effect(() => {
    const names = tree?.schemas.map((candidate) => candidate.name) ?? [];
    if (!names.includes(schemaName)) schemaName = names[0] ?? '';
  });

  function isOpen(schemaNameValue: string, tableName: string): boolean {
    const tab = workspace.activeTab;
    return (
      tab !== null &&
      tab.kind === 'table' &&
      tab.schema === schemaNameValue &&
      tab.table === tableName
    );
  }

  function reload(): void {
    if (connection) void catalog.load(connection.id, true);
  }

  // The sidebar is the fallback owner of Alt+R: an open table tab registers
  // later, so its refresh wins while it is on screen.
  $effect(() => {
    return registerShortcut('refresh', reload, {
      active: () => connection !== null && !catalog.loading,
    });
  });
</script>

<aside
  class="flex h-full min-w-[220px] max-w-[280px] grow shrink basis-[248px] flex-col border-r border-border bg-surface"
>
  <div class="space-y-2 border-b border-border p-3">
    <div class="flex gap-1.5">
      <Select
        class="min-w-0 flex-1"
        ariaLabel="Database"
        options={databaseOptions}
        value={databaseLabel}
        disabled={tree === null}
      />
      <Select
        class="min-w-0 flex-1"
        ariaLabel="Schema"
        options={schemaOptions}
        bind:value={schemaName}
        disabled={tree === null}
        mono
      />
    </div>
    <div class="flex items-center gap-1.5">
      <Input
        class="min-w-0 flex-1"
        placeholder="Filter tables"
        ariaLabel="Filter tables"
        bind:value={filter}
        disabled={tree === null}
      />
      <IconButton
        ariaLabel="Refresh tables"
        title={shortcutTitle('refresh', 'Refresh tables')}
        icon="refresh"
        disabled={catalog.loading || connection === null}
        class={catalog.loading ? '[&_svg]:animate-spin' : ''}
        onclick={reload}
      />
    </div>
  </div>

  <div class="min-h-0 flex-1 overflow-y-auto px-1.5 py-2">
    {#if catalog.loading && tree === null}
      <div class="space-y-1.5 px-1 py-1" role="status" aria-label="Loading tables">
        {#each [92, 78, 84, 64, 72, 58] as width, index (index)}
          <div
            class="h-[26px] animate-pulse rounded-control bg-raised"
            style="width: {width}%"
          ></div>
        {/each}
      </div>
    {:else if catalog.error !== null && tree === null}
      <div class="px-2 py-3">
        <p class="text-[12px] font-semibold text-bad">Cannot load tables</p>
        <p class="mt-1 flex items-start gap-1.5 text-[12px] leading-relaxed text-bad">
          <Icon name="alert" size={13} class="mt-0.5 shrink-0" />
          <span class="min-w-0 flex-1 break-words">{catalog.error}</span>
        </p>
        <Button
          size="sm"
          variant="danger"
          class="mt-2"
          onclick={reload}
          title={shortcutTitle('refresh', 'Try again')}>Try again</Button
        >
      </div>
    {:else if isEmpty}
      <p class="px-2 py-6 text-center text-[12px] text-muted">
        {needle.length > 0 ? 'No matching tables' : 'No tables in this schema'}
      </p>
    {:else if schema}
      <TreeSection title="Tables" count={tables.length}>
        {#each tables as table (table.name)}
          {@const selected = isOpen(schema.name, table.name)}
          <button
            type="button"
            aria-current={selected ? 'page' : undefined}
            onclick={() => workspace.openTable(schema.name, table.name)}
            class="flex h-[30px] w-full items-center gap-2 rounded-control px-2 text-left text-[13px] transition-colors {selected
              ? 'bg-accent-bg text-accent'
              : 'text-text hover:bg-raised'}"
          >
            <Icon
              name="table"
              size={14}
              class={selected ? 'text-accent' : 'text-muted'}
            />
            <span class="flex-1 truncate">{table.name}</span>
            {#if table.row_estimate !== null}
              <span class="font-mono text-[11px] text-muted">
                {formatNumber(table.row_estimate)}
              </span>
            {/if}
          </button>
        {/each}
      </TreeSection>

      <TreeSection title="Views" count={views.length}>
        {#each views as view (view.name)}
          {@const selected = isOpen(schema.name, view.name)}
          <button
            type="button"
            aria-current={selected ? 'page' : undefined}
            onclick={() => workspace.openTable(schema.name, view.name)}
            class="flex h-[30px] w-full items-center gap-2 rounded-control px-2 text-left text-[13px] transition-colors {selected
              ? 'bg-accent-bg text-accent'
              : 'text-muted hover:bg-raised hover:text-text'}"
          >
            <Icon name="eye" size={14} class={selected ? 'text-accent' : 'text-muted'} />
            <span class="flex-1 truncate">{view.name}</span>
            {#if view.row_estimate !== null}
              <span class="font-mono text-[11px] text-muted">
                {formatNumber(view.row_estimate)}
              </span>
            {/if}
          </button>
        {/each}
      </TreeSection>

      <TreeSection title="Enums" count={enums.length}>
        {#each enums as item (item.name)}
          <div
            class="flex h-[26px] items-center pl-[30px] pr-2 font-mono text-[12px] text-muted"
            title="{item.name} ({item.values.length} values)"
          >
            <span class="truncate">{item.name}</span>
          </div>
        {/each}
      </TreeSection>
    {/if}
  </div>

  {#if catalog.error !== null && tree !== null}
    <p class="flex items-start gap-1.5 border-t border-border px-3 py-2 text-[11px] leading-snug text-bad">
      <Icon name="alert" size={12} class="mt-0.5 shrink-0" />
      <span class="min-w-0 flex-1 break-words">{catalog.error}</span>
    </p>
  {/if}
</aside>
