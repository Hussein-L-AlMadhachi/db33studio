<script lang="ts">
  import type { Row, TableColumn } from '../../api/types';
  import { displayValue, prettyJson } from '../../format';
  import { fadeIn } from '../../motion';
  import { workspace } from '../../stores/workspace.svelte';
  import Badge from '../ui/Badge.svelte';
  import Button from '../ui/Button.svelte';
  import CopyButton from '../ui/CopyButton.svelte';
  import { parseReference, quoteLiteral } from './tableState.svelte';

  interface Props {
    columns: TableColumn[];
    row: Row | null;
    rowNumber: number | null;
    schema: string | null;
  }

  let { columns, row, rowNumber, schema }: Props = $props();

  const pkColumn = $derived(columns.find((column) => column.is_primary_key) ?? null);
  const headerLabel = $derived(pkColumn?.name ?? 'row');
  const headerValue = $derived(
    row !== null && pkColumn !== null
      ? displayValue(row[pkColumn.name]).text
      : rowNumber === null
        ? ''
        : String(rowNumber),
  );

  const foreignKeys = $derived(
    row === null
      ? []
      : columns.filter((column) => column.is_foreign_key && column.references !== null),
  );

  function canOpen(column: TableColumn): boolean {
    if (row === null || column.references === null) return false;
    return (
      parseReference(column.references, schema) !== null &&
      quoteLiteral(row[column.name]) !== null
    );
  }

  function openRow(column: TableColumn): void {
    if (row === null || column.references === null) return;
    const target = parseReference(column.references, schema);
    if (target === null) return;
    const literal = quoteLiteral(row[column.name]);
    if (literal === null) return;

    const tabId = workspace.openTable(target.schema ?? '', target.table, {
      where: `"${target.column}" = ${literal}`,
    });
    // A reused tab may be paged; the referenced row must be on screen.
    workspace.patchTab(tabId, { offset: 0 });
  }
</script>

<aside
  aria-label="Row inspector"
  class="flex w-[300px] shrink-0 flex-col overflow-hidden border-l border-border bg-surface"
>
  {#if row === null}
    <div
      class="flex min-h-0 flex-1 items-center justify-center px-6 text-center"
      in:fadeIn
    >
      <p class="text-[12px] leading-relaxed text-muted">
        Select a row with its number to inspect the fields and follow foreign keys.
      </p>
    </div>
  {:else}
    <div
      class="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3.5 py-3"
      in:fadeIn
    >
      <div class="text-[13px] font-semibold">
        Row
        <span class="mono font-normal text-muted">{headerLabel} = {headerValue}</span>
      </div>
      <CopyButton
        text={prettyJson(row)}
        label="Copy JSON"
        size="sm"
        title="Copy row as JSON"
        shortcut="copy"
      />
    </div>

    <div class="min-h-0 flex-1 overflow-auto py-1.5" in:fadeIn>
      {#each columns as column (column.name)}
        {@const display = displayValue(row[column.name])}
        <div class="flex flex-col gap-[3px] px-3.5 py-[7px]">
          <div class="flex justify-between gap-2">
            <span class="text-[12px] text-muted">{column.name}</span>
            <span class="font-mono text-[11px] text-faint">{column.data_type}</span>
          </div>
          <div
            class="mono whitespace-pre-wrap break-words {display.kind === 'null'
              ? 'italic text-faint'
              : ''} {display.kind === 'bool' ? 'text-accent' : ''}"
          >
            {display.text}
          </div>
        </div>
      {/each}

      {#each foreignKeys as column (column.name)}
        {@const target = column.references
          ? parseReference(column.references, schema)
          : null}
        <div class="mx-3.5 mb-3.5 overflow-hidden rounded-card border border-border">
          <div class="flex flex-wrap items-center gap-1.5 bg-raised px-2.5 py-2 text-[12px]">
            <Badge tone="fk" label="FK" />
            <span class="font-mono">{column.name}</span>
            <span class="text-muted">&#8594;</span>
            <span class="font-mono text-fk">{column.references}</span>
          </div>
          <div class="p-2.5">
            <Button
              size="sm"
              variant="ghost"
              class="px-0 text-accent"
              disabled={!canOpen(column)}
              title={canOpen(column)
                ? `Open ${target?.table ?? 'referenced'} filtered to this row`
                : 'No value to look up'}
              onclick={() => openRow(column)}
            >
              Open {target?.table ?? 'referenced'} row &#8594;
            </Button>
          </div>
        </div>
      {/each}
    </div>
  {/if}
</aside>
