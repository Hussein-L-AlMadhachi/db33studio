<script lang="ts" module>
  export interface DataGridColumn {
    name: string;
    data_type?: string;
    is_primary_key?: boolean;
    is_foreign_key?: boolean;
    references?: string | null;
  }
</script>

<script lang="ts">
  import { tick } from 'svelte';
  import type { Row } from '../../api/types';
  import { displayValue } from '../../format';
  import Badge from '../ui/Badge.svelte';
  import Icon from '../ui/Icon.svelte';

  interface Props {
    columns: DataGridColumn[];
    rows: Row[];
    selectedIndex: number | null;
    onselect?: (index: number) => void;
    showRowNumbers?: boolean;
    emptyMessage?: string;
    /** First row number shown, for paged data. */
    offset?: number;
  }

  let {
    columns,
    rows,
    selectedIndex,
    onselect,
    showRowNumbers = true,
    emptyMessage = 'No rows',
    offset = 0,
  }: Props = $props();

  /** Width every column starts at, so the grid does not resize as you scroll. */
  const DEFAULT_COLUMN_WIDTH = 200;
  const ROW_NUMBER_WIDTH = 36;

  const columnCount = $derived(columns.length + (showRowNumbers ? 1 : 0));

  let table = $state<HTMLTableElement | null>(null);
  /** True for the single task used to measure natural widths; never painted. */
  let measuring = $state(false);
  /** Columns the reader widened, keyed by name, holding the measured width. */
  let fitWidths = $state<Record<string, number>>({});

  let seenColumns = '';

  // Different columns mean different data, so a pinned width must not leak
  // from the previous table (or the previous query result) into this one.
  $effect(() => {
    const signature = columns.map((column) => column.name).join('\u0000');
    if (signature === seenColumns) return;
    seenColumns = signature;
    fitWidths = {};
  });

  function widthOf(column: DataGridColumn): number {
    return fitWidths[column.name] ?? DEFAULT_COLUMN_WIDTH;
  }

  /**
   * A definite table width is what makes `table-layout: fixed` take effect:
   * with an auto width the browser falls back to sizing columns by content.
   * `min-width: 100%` still lets a short list of columns fill the panel.
   */
  const tableWidth = $derived(
    (showRowNumbers ? ROW_NUMBER_WIDTH : 0) +
      columns.reduce((total, column) => total + widthOf(column), 0),
  );

  /** How much of a clipped cell's edge counts as the ellipsis. */
  const ELLIPSIS_HIT = 20;

  /**
   * Pins a column at its natural width: the width the browser gives it when
   * every column is sized by its content. Fixed layout means no column can be
   * widened by the data, so the measure runs with the fixed widths switched
   * off and is read back in the same task.
   */
  async function fit(index: number, column: DataGridColumn): Promise<void> {
    if (fitWidths[column.name] !== undefined) return;

    const node = table;
    if (node === null) return;

    measuring = true;
    await tick();

    const headers = node.querySelectorAll<HTMLElement>('thead th');
    const header = headers[showRowNumbers ? index + 1 : index];
    const natural = header?.getBoundingClientRect().width ?? 0;

    measuring = false;
    // A sub-pixel is enough to round the last glyph into an ellipsis.
    if (natural > 0) fitWidths = { ...fitWidths, [column.name]: Math.ceil(natural) + 1 };
  }

  /** Puts the default width back. */
  function restore(column: DataGridColumn): void {
    const next = { ...fitWidths };
    delete next[column.name];
    fitWidths = next;
  }

  function toggleFit(index: number, column: DataGridColumn): void {
    if (fitWidths[column.name] !== undefined) restore(column);
    else void fit(index, column);
  }

  /**
   * Double-clicking a header toggles its width, the way a spreadsheet autofits
   * a column. The status icon already handled its own click, so a double-click
   * that lands on it must not toggle a second time.
   */
  function handleHeaderDblClick(event: MouseEvent, index: number, column: DataGridColumn): void {
    const target = event.target;
    if (target instanceof Element && target.closest('button') !== null) return;
    toggleFit(index, column);
  }

  /** True when the cell's text needs more room than the cell has. */
  function clipped(cell: HTMLElement): boolean {
    if (cell.firstChild === null) return false;

    const range = document.createRange();
    range.selectNodeContents(cell);
    const text = range.getBoundingClientRect().width;
    range.detach();

    const style = getComputedStyle(cell);
    const inner =
      cell.clientWidth -
      (Number.parseFloat(style.paddingLeft) || 0) -
      (Number.parseFloat(style.paddingRight) || 0);
    return text > inner + 0.5;
  }

  /**
   * A click on the ellipsis of a clipped cell widens its column. Elsewhere the
   * cell keeps behaving like text, so selecting a value for copying still
   * works: only the clipped edge, and only a click that selected nothing,
   * counts as a resize request.
   */
  function handleCellClick(event: MouseEvent, index: number, column: DataGridColumn): void {
    if (event.button !== 0) return;
    if (window.getSelection()?.isCollapsed === false) return;

    // Resolve the cell from the event target: click handlers are delegated, so
    // the event bubbles up from whatever inside the cell was hit.
    const target = event.target;
    if (!(target instanceof Element)) return;
    const cell = target.closest('td');
    if (cell === null) return;

    const style = getComputedStyle(cell);
    const contentRight =
      cell.getBoundingClientRect().right - (Number.parseFloat(style.paddingRight) || 0);
    if (event.clientX < contentRight - ELLIPSIS_HIT) return;

    if (clipped(cell)) void fit(index, column);
  }
</script>

<div class="h-full min-h-0 overflow-auto">
  <table
    bind:this={table}
    class="border-separate border-spacing-0 text-left {measuring ? 'natural' : 'table-fixed'}"
    style={measuring ? undefined : `width: ${tableWidth}px; min-width: 100%`}
  >
    <colgroup>
      {#if showRowNumbers}
        <col style="width: {ROW_NUMBER_WIDTH}px" />
      {/if}
      {#each columns as column (column.name)}
        <col style={measuring ? undefined : `width: ${widthOf(column)}px`} />
      {/each}
    </colgroup>
    <thead>
      <tr>
        {#if showRowNumbers}
          <th
            scope="col"
            class="sticky top-0 z-10 w-9 border-b border-r border-border bg-raised px-3 py-[7px] text-center text-[11px] font-medium text-muted"
          >
            #
          </th>
        {/if}
        {#each columns as column, index (column.name)}
          {@const fitted = fitWidths[column.name] !== undefined}
          {@const hint = fitted ? 'double-click to restore the width' : 'double-click to fit'}
          <th
            scope="col"
            class="sticky top-0 z-10 overflow-hidden border-b border-r border-border bg-raised px-3 py-[7px] font-medium"
            title="{column.name} ({hint})"
            ondblclick={(event) => handleHeaderDblClick(event, index, column)}
          >
            <div class="flex min-w-0 items-center gap-1.5">
              {#if column.is_primary_key}
                <span title="Primary key"><Badge tone="pk" label="PK" /></span>
              {/if}
              {#if column.is_foreign_key}
                <span title="Foreign key"><Badge tone="fk" label="FK" /></span>
              {/if}
              <span class="min-w-0 truncate text-[12.5px]">{column.name}</span>
              <button
                type="button"
                class="ml-auto -mr-1 shrink-0 rounded-[3px] p-0.5 transition-colors {fitted
                  ? 'text-accent hover:bg-accent-bg'
                  : 'text-faint opacity-60 hover:text-text hover:opacity-100'}"
                aria-label={fitted
                  ? `Restore the default width of ${column.name}`
                  : `Fit ${column.name} to its content`}
                aria-pressed={fitted}
                title={fitted
                  ? 'Restore the default width (or double-click the header)'
                  : 'Fit to content (or double-click the header)'}
                onclick={(event) => {
                  event.stopPropagation();
                  toggleFit(index, column);
                }}
              >
                <Icon name={fitted ? 'shrink' : 'expand'} size={12} />
              </button>
            </div>
            {#if column.data_type}
              <div class="mt-0.5 truncate font-mono text-[11px] font-normal text-muted">
                {column.data_type}
              </div>
            {/if}
          </th>
        {/each}
      </tr>
    </thead>
    <tbody>
      {#each rows as row, index (index)}
        {@const selected = selectedIndex === index}
        <tr class={selected ? 'bg-accent-bg' : 'hover:bg-raised/40'}>
          {#if showRowNumbers}
            <td class="w-9 border-b border-r border-border p-0 text-center align-middle">
              {#if onselect}
                <button
                  type="button"
                  class="h-[31px] w-9 text-[11px] text-muted transition-colors hover:text-text {selected
                    ? 'text-accent'
                    : ''}"
                  aria-label="Inspect row {offset + index + 1}"
                  onclick={() => onselect?.(index)}
                >
                  {offset + index + 1}
                </button>
              {:else}
                <span class="text-[11px] text-faint {selected ? 'text-accent' : ''}">
                  {offset + index + 1}
                </span>
              {/if}
            </td>
          {/if}
          {#each columns as column, index (column.name)}
            {@const display = displayValue(row[column.name])}
            {@const tone =
              display.kind === 'bool'
                ? 'text-accent'
                : display.kind === 'null'
                  ? 'italic text-faint'
                  : ''}
            <td
              class="mono h-8 truncate-cell border-b border-r border-border px-3 align-middle {tone}"
              title={display.kind === 'json' ? display.text : undefined}
              onclick={(event) => handleCellClick(event, index, column)}
            >
              {display.text}
            </td>
          {/each}
        </tr>
      {/each}
      {#if rows.length === 0}
        <tr>
          <td colspan={columnCount} class="px-3 py-8 text-center text-[12px] text-muted">
            {emptyMessage}
          </td>
        </tr>
      {/if}
    </tbody>
  </table>
</div>

<style>
  /*
   * Layout used only to measure: columns size to their content and the table to
   * the columns, rather than the fixed widths the grid normally uses. It exists
   * between two synchronous state changes, so it is never painted.
   */
  table.natural {
    table-layout: auto;
    width: max-content;
    min-width: 0;
  }
</style>
