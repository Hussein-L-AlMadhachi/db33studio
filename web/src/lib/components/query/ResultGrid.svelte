<script lang="ts">
  import { tick } from 'svelte';
  import type { StatementResult } from '../../api/types';
  import { downloadText, formatDuration, formatNumber, rowsToCsv } from '../../format';
  import { fadeIn, fadeOut, reorder, slideIn, slideOut } from '../../motion';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import DataGrid from '../data/DataGrid.svelte';
  import Button from '../ui/Button.svelte';
  import Icon from '../ui/Icon.svelte';

  interface Props {
    statements: StatementResult[];
    selectedIndex: number;
    onselect: (index: number) => void;
  }

  let { statements, selectedIndex, onselect }: Props = $props();

  const lastIndex = $derived(Math.max(statements.length - 1, 0));
  const activeIndex = $derived(Math.min(Math.max(selectedIndex, 0), lastIndex));
  const statement = $derived<StatementResult | null>(statements[activeIndex] ?? null);

  const columns = $derived(statement?.columns ?? []);
  const rows = $derived(statement?.rows ?? []);
  const hasColumns = $derived(columns.length > 0);
  const rowCount = $derived(statement?.row_count ?? 0);

  // SQLite reports no type information for query columns, so fall back to the
  // first non-null value to decide whether a column is numeric.
  const gridColumns = $derived(
    columns.map((column) => {
      const ambiguous = !column.data_type || column.data_type.toLowerCase() === 'text';
      if (!ambiguous) return column;
      const sample = rows.find((row) => typeof row[column.name] === 'number')?.[column.name];
      return typeof sample === 'number' ? { ...column, is_numeric: true } : column;
    }),
  );

  function commandLabel(item: StatementResult): string {
    const command = item.command?.trim();
    if (command) return command.toUpperCase();
    return item.columns.length > 0 ? 'RESULT' : 'STATEMENT';
  }

  function countLabel(item: StatementResult): string {
    if (item.columns.length > 0) {
      const count = item.rows.length;
      return `${formatNumber(count)} ${count === 1 ? 'row' : 'rows'}`;
    }
    return `${formatNumber(item.row_count)} ${item.row_count === 1 ? 'row affected' : 'rows affected'}`;
  }

  function exportCsv(): void {
    if (statement === null || rows.length === 0) return;
    downloadText(
      `query-result-${activeIndex + 1}.csv`,
      rowsToCsv(
        columns.map((column) => column.name),
        rows,
      ),
      'text/csv;charset=utf-8',
    );
  }

  // Same chord as the table toolbar's Export: one key exports what is on screen.
  $effect(() => registerShortcut('export', exportCsv, { active: () => rows.length > 0 }));

  async function handleTabKey(event: KeyboardEvent, index: number): Promise<void> {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    event.preventDefault();

    const delta = event.key === 'ArrowRight' ? 1 : -1;
    const next = (index + delta + statements.length) % statements.length;

    // currentTarget is only valid while the event is dispatched, so grab the
    // tab strip before awaiting the re-render.
    const list = (event.currentTarget as HTMLElement | null)?.parentElement ?? null;
    onselect(next);

    await tick();
    const tabs = list?.querySelectorAll<HTMLButtonElement>('[role="tab"]');
    tabs?.[next]?.focus();
  }
</script>

<div class="flex min-h-0 flex-1 flex-col">
  {#if statements.length > 1}
    <div
      class="flex shrink-0 items-stretch overflow-x-auto border-b border-border bg-surface"
      role="tablist"
      aria-label="Statements"
    >
      {#each statements as item, index (item.id)}
        {@const active = index === activeIndex}
        <button
          type="button"
          role="tab"
          aria-selected={active}
          tabindex={active ? 0 : -1}
          class="flex shrink-0 items-center gap-2 border-b-2 px-3 py-2 transition-colors {active
            ? 'border-accent bg-bg text-text'
            : 'border-transparent text-muted hover:bg-raised/60 hover:text-text'}"
          onclick={() => onselect(index)}
          onkeydown={(event) => void handleTabKey(event, index)}
          animate:reorder
          in:fadeIn
          out:fadeOut
        >
          <span class="mono text-[10px] text-faint">{index + 1}</span>
          <span class="text-[12px] font-medium">{commandLabel(item)}</span>
          <span class="mono text-[11px] text-muted">{countLabel(item)}</span>
          <span class="mono text-[11px] text-faint">{formatDuration(item.duration_ms)}</span>
        </button>
      {/each}
    </div>
  {/if}

  <!-- The branches stack in one cell so the outgoing panel can fade while the
       next one fades in, without both claiming a share of the height. -->
  <div class="relative min-h-0 flex-1">
    {#if statement === null}
      <div
        class="absolute inset-0 flex items-center justify-center px-6 text-[12px] text-muted"
        in:fadeIn
        out:fadeOut
      >
        No rows returned.
      </div>
    {:else if hasColumns}
      <div class="absolute inset-0" in:fadeIn out:fadeOut>
        <DataGrid
          columns={gridColumns}
          {rows}
          selectedIndex={null}
          showRowNumbers
          emptyMessage="No rows returned"
        />
      </div>
    {:else}
      <div
        class="absolute inset-0 flex items-center justify-center px-6"
        in:fadeIn
        out:fadeOut
      >
        <div class="text-center">
          {#if rowCount > 0}
            <p class="text-[13px] font-medium">Statement executed.</p>
            <p class="mt-1 text-[12px] text-muted">
              {formatNumber(rowCount)} {rowCount === 1 ? 'row' : 'rows'} affected.
            </p>
          {:else}
            <p class="text-[13px] text-muted">No rows returned.</p>
          {/if}
        </div>
      </div>
    {/if}
  </div>

  {#if statement !== null}
    <!-- The footer is a fixed row: slide the wrapper so the panel above it
         grows back instead of jumping when the last statement disappears. -->
    <div class="shrink-0" in:slideIn out:slideOut>
      <footer
        class="flex h-[34px] shrink-0 items-center gap-3.5 border-t border-border bg-surface px-4 text-[12px] text-muted"
        in:fadeIn
        out:fadeOut
      >
        <span>
          {#if hasColumns}
            {formatNumber(rows.length)}
            {rows.length === 1 ? 'row' : 'rows'}
          {:else}
            {formatNumber(rowCount)}
            {rowCount === 1 ? 'row affected' : 'rows affected'}
          {/if}
        </span>
        <span class="mono">{formatDuration(statement.duration_ms)}</span>
        {#if statement.truncated}
          <span class="flex items-center gap-1 text-warn">
            <Icon name="alert" size={12} />
            Showing the first {formatNumber(rows.length)} rows
          </span>
        {/if}
        <span class="flex-1"></span>
        <Button
          size="sm"
          disabled={rows.length === 0}
          title={shortcutTitle('export', 'Download these rows as CSV')}
          onclick={exportCsv}
        >
          <Icon name="download" size={12} />
          Copy CSV
        </Button>
      </footer>
    </div>
  {/if}
</div>
