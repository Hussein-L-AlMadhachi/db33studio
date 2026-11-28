<script lang="ts">
  import { ApiError, errorMessage } from '../../api/client';
  import { fetchTableData } from '../../api/schema';
  import type { Row, TableColumn, TableData } from '../../api/types';
  import { downloadText, rowsToCsv } from '../../format';
  import { fadeOut, flyIn, sideIn, sideOut } from '../../motion';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import { connections } from '../../stores/connections.svelte';
  import { layout } from '../../stores/layout.svelte';
  import {
    workspace,
    type Tab,
    type TableView,
  } from '../../stores/workspace.svelte';
  import DataGrid from '../data/DataGrid.svelte';
  import Button from '../ui/Button.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import Icon from '../ui/Icon.svelte';
  import FilterBar from './FilterBar.svelte';
  import Pagination from './Pagination.svelte';
  import RowInspector from './RowInspector.svelte';
  import StructureView from './StructureView.svelte';
  import TableToolbar from './TableToolbar.svelte';

  interface Props {
    tab: Tab;
  }

  let { tab }: Props = $props();

  interface TableError {
    code: string;
    message: string;
  }

  interface DataRequest {
    schema: string | null;
    table: string;
    where: string | null;
    orderBy: string | null;
    limit: number;
    offset: number;
  }

  let data = $state<TableData | null>(null);
  let loading = $state(false);
  let dataError = $state<TableError | null>(null);
  let selectedIndex = $state<number | null>(null);

  let dataRefreshToken = $state(0);
  let structureRefreshToken = $state(0);
  let structureLoading = $state(false);
  let structureDdl = $state<string | null>(null);

  const view = $derived<TableView>(tab.view === 'structure' ? 'structure' : 'data');
  const schema = $derived(tab.schema ?? null);
  const tableName = $derived(tab.table ?? '');

  const identityKey = $derived(
    `${connections.activeId ?? 0}\u0000${schema ?? ''}\u0000${tableName}`,
  );
  const selectionKey = $derived(
    `${identityKey}\u0000${tab.where ?? ''}\u0000${tab.orderBy ?? ''}\u0000${tab.limit ?? 100}\u0000${tab.offset ?? 0}`,
  );
  const requestKey = $derived(`${selectionKey}\u0000${dataRefreshToken}`);

  const columns = $derived<TableColumn[]>(data?.columns ?? []);
  const rows = $derived<Row[]>(data?.rows ?? []);
  const selectedRow = $derived(selectedIndex === null ? null : (rows[selectedIndex] ?? null));
  const selectedRowNumber = $derived(
    selectedIndex === null ? null : (tab.offset ?? 0) + selectedIndex + 1,
  );
  const busy = $derived(view === 'structure' ? structureLoading : loading);
  const canExport = $derived(
    view === 'structure' ? structureDdl !== null : rows.length > 0,
  );

  let requestId = 0;
  let lastRequestKey = '';
  let lastSelectionKey = '';

  function toTableError(caught: unknown): TableError {
    if (caught instanceof ApiError) {
      return { code: caught.code, message: caught.message };
    }
    return { code: 'Error', message: errorMessage(caught) };
  }

  async function loadData(connectionId: number, query: DataRequest): Promise<void> {
    const request = ++requestId;
    loading = true;
    dataError = null;

    try {
      const result = await fetchTableData(connectionId, query);
      if (request !== requestId) return;
      data = result;
    } catch (caught) {
      if (request !== requestId) return;
      dataError = toTableError(caught);
    } finally {
      if (request === requestId) loading = false;
    }
  }

  $effect(() => {
    const key = requestKey;
    const selection = selectionKey;
    const connectionId = connections.activeId;
    const table = tab.table ?? '';
    const schemaName = tab.schema ?? null;
    const where = (tab.where ?? '').trim();
    const orderBy = (tab.orderBy ?? '').trim();
    const limit = tab.limit ?? 100;
    const offset = tab.offset ?? 0;

    if (connectionId === null || table === '') {
      requestId += 1;
      lastRequestKey = '';
      lastSelectionKey = '';
      data = null;
      loading = false;
      dataError = null;
      return;
    }

    if (key === lastRequestKey) return;
    lastRequestKey = key;

    if (selection !== lastSelectionKey) {
      lastSelectionKey = selection;
      selectedIndex = null;
    }

    void loadData(connectionId, {
      schema: schemaName,
      table,
      where: where === '' ? null : where,
      orderBy: orderBy === '' ? null : orderBy,
      limit,
      offset,
    });
  });

  function refresh(): void {
    if (view === 'structure') structureRefreshToken += 1;
    else dataRefreshToken += 1;
  }

  function retryData(): void {
    dataRefreshToken += 1;
  }

  function patchTab(patch: Partial<Tab>): void {
    workspace.patchTab(tab.id, patch);
  }

  function changeView(next: TableView): void {
    patchTab({ view: next });
  }

  function goPrev(): void {
    const limit = tab.limit ?? 100;
    patchTab({ offset: Math.max(0, (tab.offset ?? 0) - limit) });
  }

  function goNext(): void {
    const limit = tab.limit ?? 100;
    patchTab({ offset: (tab.offset ?? 0) + limit });
  }

  function exportView(): void {
    const name = tableName === '' ? tab.title : tableName;
    const base = schema === null ? name : `${schema}.${name}`;

    if (view === 'structure') {
      if (structureDdl !== null) {
        downloadText(`${base}.sql`, structureDdl, 'text/plain;charset=utf-8');
      }
      return;
    }
    if (data === null || data.rows.length === 0) return;

    downloadText(
      `${base}.csv`,
      rowsToCsv(
        data.columns.map((column) => column.name),
        data.rows,
      ),
      'text/csv;charset=utf-8',
    );
  }

  // Toolbar actions of the table that is open right now.
  $effect(() => {
    const cleanups = [
      registerShortcut('showData', () => changeView('data')),
      registerShortcut('showStructure', () => changeView('structure')),
      registerShortcut('refresh', refresh),
      registerShortcut('export', exportView, { active: () => canExport }),
      registerShortcut('toggleInspector', () => layout.toggleInspector(), {
        active: () => view === 'data',
      }),
    ];

    return () => {
      for (const cleanup of cleanups) cleanup();
    };
  });
</script>

{#if connections.activeId === null || tableName === ''}
  <div class="flex h-full items-center justify-center" role="tabpanel" aria-label={tab.title}>
    <EmptyState
      icon="table"
      title="No table selected"
      description="Choose a table or view from the object tree to browse its rows."
    />
  </div>
{:else}
  <div class="flex h-full min-h-0 flex-col overflow-hidden" role="tabpanel" aria-label={tab.title}>
    <TableToolbar
      {tab}
      totalRows={data?.total_rows ?? null}
      loading={busy}
      {canExport}
      onRefresh={refresh}
      onExport={exportView}
      onViewChange={changeView}
    />

    <!-- Both views share one stacking area, so the outgoing view fades while the
         incoming one flies in without either of them pushing the other. -->
    <div class="relative flex min-h-0 flex-1">
      {#if view === 'data'}
        <div
          class="absolute inset-0 flex min-h-0 flex-col"
          in:flyIn={{ y: 4 }}
          out:fadeOut
        >
          <FilterBar {tab} onApply={patchTab} />

          {#if dataError !== null}
            <div
              class="flex shrink-0 items-start gap-2 border-b border-bad/40 bg-bad/10 px-4 py-2 text-bad"
              role="alert"
            >
              <Icon name="alert" size={14} class="mt-0.5" />
              <div class="min-w-0 flex-1">
                <p class="break-words font-mono text-[12px] leading-relaxed">
                  {dataError.message}
                </p>
                {#if dataError.code !== 'QueryFailed'}
                  <p class="text-[11px] text-bad/80">{dataError.code}</p>
                {/if}
              </div>
              <Button
                size="sm"
                variant="danger"
                title={shortcutTitle('refresh', 'Retry loading this table')}
                onclick={retryData}>Retry</Button
              >
            </div>
          {/if}

          <div class="flex min-h-0 flex-1">
            <div class="flex min-w-0 flex-1 flex-col">
              <div class="min-h-0 flex-1">
                <DataGrid
                  {columns}
                  {rows}
                  {selectedIndex}
                  offset={data?.offset ?? (tab.offset ?? 0)}
                  onselect={(index) => (selectedIndex = index)}
                  emptyMessage={tab.where
                    ? 'No rows match this filter.'
                    : 'No rows in this table.'}
                />
              </div>
            </div>
            {#if !layout.inspectorCollapsed}
              <div
                class="flex shrink-0"
                in:sideIn={{ side: 'right' }}
                out:sideOut={{ side: 'right' }}
              >
                <RowInspector
                  {columns}
                  row={selectedRow}
                  rowNumber={selectedRowNumber}
                  {schema}
                />
              </div>
            {/if}
          </div>

          <Pagination
            total={data?.total_rows ?? 0}
            returned={data?.returned_rows ?? rows.length}
            limit={data?.limit ?? (tab.limit ?? 100)}
            offset={data?.offset ?? (tab.offset ?? 0)}
            durationMs={data?.duration_ms ?? null}
            {loading}
            onPrev={goPrev}
            onNext={goNext}
          />
        </div>
      {:else if connections.activeId !== null}
        <div
          class="absolute inset-0 min-h-0"
          in:flyIn={{ y: 4 }}
          out:fadeOut
        >
          <StructureView
            connectionId={connections.activeId}
            {schema}
            table={tableName}
            dialect={connections.active?.engine ?? 'sqlite'}
            refreshToken={structureRefreshToken}
            bind:ddl={structureDdl}
            bind:loading={structureLoading}
          />
        </div>
      {/if}
    </div>
  </div>
{/if}
