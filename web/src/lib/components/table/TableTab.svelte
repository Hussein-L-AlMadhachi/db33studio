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
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import Spinner from '../ui/Spinner.svelte';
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

  interface DataSnapshot {
    /** The selection the rows were fetched for. */
    key: string;
    data: TableData;
  }

  interface DataFailure {
    key: string;
    error: TableError;
  }

  /**
   * Rows and failures are stored with the selection they belong to. Switching
   * tabs swaps both keys at once, so a failed table can never keep showing the
   * rows of the one before it.
   */
  let dataEntry = $state<DataSnapshot | null>(null);
  let dataFailure = $state<DataFailure | null>(null);
  let loading = $state(false);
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

  const currentData = $derived(
    dataEntry !== null && dataEntry.key === selectionKey ? dataEntry.data : null,
  );
  const dataError = $derived(
    dataFailure !== null && dataFailure.key === selectionKey
      ? dataFailure.error
      : null,
  );

  const columns = $derived<TableColumn[]>(currentData?.columns ?? []);
  const rows = $derived<Row[]>(currentData?.rows ?? []);
  const selectedRow = $derived(selectedIndex === null ? null : (rows[selectedIndex] ?? null));
  const selectedRowNumber = $derived(
    selectedIndex === null ? null : (tab.offset ?? 0) + selectedIndex + 1,
  );
  const busy = $derived(view === 'structure' ? structureLoading : loading);
  const canExport = $derived(
    view === 'structure'
      ? structureDdl !== null
      : (currentData?.rows.length ?? 0) > 0,
  );

  let requestId = 0;
  let lastRequestKey = '';
  let lastSelectionKey = '';
  let lastIdentityKey = '';

  function toTableError(caught: unknown): TableError {
    if (caught instanceof ApiError) {
      return { code: caught.code, message: caught.message };
    }
    return { code: 'Error', message: errorMessage(caught) };
  }

  async function loadData(
    connectionId: number,
    key: string,
    query: DataRequest,
  ): Promise<void> {
    const request = ++requestId;
    loading = true;
    dataFailure = null;

    try {
      const result = await fetchTableData(connectionId, query);
      if (request !== requestId) return;
      dataEntry = { key, data: result };
    } catch (caught) {
      if (request !== requestId) return;
      dataFailure = { key, error: toTableError(caught) };
    } finally {
      if (request === requestId) loading = false;
    }
  }

  $effect(() => {
    const key = requestKey;
    const selection = selectionKey;
    const identity = identityKey;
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
      dataEntry = null;
      dataFailure = null;
      loading = false;
      structureDdl = null;
      return;
    }

    if (key === lastRequestKey) return;
    lastRequestKey = key;

    if (selection !== lastSelectionKey) {
      lastSelectionKey = selection;
      selectedIndex = null;
    }

    // The toolbar export belongs to this table only.
    if (identity !== lastIdentityKey) {
      lastIdentityKey = identity;
      structureDdl = null;
    }

    void loadData(connectionId, selection, {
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
    if (currentData === null || currentData.rows.length === 0) return;

    downloadText(
      `${base}.csv`,
      rowsToCsv(
        currentData.columns.map((column) => column.name),
        currentData.rows,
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
      totalRows={currentData?.total_rows ?? null}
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

          {#if dataError !== null && currentData === null}
            <div class="flex min-h-0 flex-1 items-center justify-center p-4">
              <ErrorState
                title={dataError.code === 'ConnectionFailed'
                  ? 'Database unavailable'
                  : 'Cannot load this table'}
                message={dataError.message}
                code={dataError.code}
                onRetry={retryData}
              />
            </div>
          {:else if currentData === null}
            <div
              class="flex min-h-0 flex-1 items-center justify-center text-muted"
              role="status"
              aria-label="Loading rows"
            >
              <Spinner size={18} />
            </div>
          {:else}
            {#if dataError !== null}
              <div
                class="flex shrink-0 items-start gap-2 border-b border-bad/40 bg-bad/10 px-4 py-2 text-bad"
                role="alert"
              >
                <Icon name="alert" size={14} class="mt-0.5" />
                <div class="min-w-0 flex-1">
                  <p class="text-[12px] font-semibold">
                    Could not refresh these rows. Showing the last loaded result.
                  </p>
                  <p class="break-words font-mono text-[12px] leading-relaxed text-text">
                    {dataError.message}
                  </p>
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
                    offset={currentData.offset}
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
              total={currentData.total_rows}
              returned={currentData.returned_rows}
              limit={currentData.limit}
              offset={currentData.offset}
              durationMs={currentData.duration_ms}
              {loading}
              onPrev={goPrev}
              onNext={goNext}
            />
          {/if}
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
