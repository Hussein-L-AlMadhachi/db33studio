<script lang="ts">
  import { untrack } from 'svelte';
  import { ApiError, errorMessage } from '../../api/client';
  import { runQuery } from '../../api/query';
  import type { QueryResponse, StatementResult } from '../../api/types';
  import { formatDuration, formatNumber } from '../../format';
  import type { Dialect } from '../../highlight';
  import { fadeIn, fadeOut, flyIn, slideIn, slideOut } from '../../motion';
  import { registerShortcut, shortcutLabel, shortcutTitle } from '../../shortcuts';
  import { catalog } from '../../stores/catalog.svelte';
  import { columns } from '../../stores/columns.svelte';
  import { connections } from '../../stores/connections.svelte';
  import { workspace, type Tab } from '../../stores/workspace.svelte';
  import Badge from '../ui/Badge.svelte';
  import Button from '../ui/Button.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import Icon from '../ui/Icon.svelte';
  import IconButton from '../ui/IconButton.svelte';
  import Spinner from '../ui/Spinner.svelte';
  import ResultGrid from './ResultGrid.svelte';
  import SqlEditor from './SqlEditor.svelte';

  interface Props {
    tab: Tab;
  }

  let { tab }: Props = $props();

  const QUERY_LIMIT = 1000;

  const EDITOR_HEIGHT_KEY = 'db33studio-query-editor-height';
  const DEFAULT_EDITOR_HEIGHT = 360;
  const MIN_EDITOR_HEIGHT = 180;
  const MIN_RESULTS_HEIGHT = 160;
  const RESIZE_STEP = 24;

  function readStoredHeight(): number {
    try {
      const raw = window.localStorage.getItem(EDITOR_HEIGHT_KEY);
      const value = raw === null ? Number.NaN : Number.parseInt(raw, 10);
      if (Number.isFinite(value)) return Math.max(MIN_EDITOR_HEIGHT, value);
    } catch {
      // Storage can be disabled (private mode); use the default.
    }
    return DEFAULT_EDITOR_HEIGHT;
  }

  /** Height of the editor + results area, measured for the drag bounds. */
  let bodyHeight = $state(0);
  let editorHeight = $state(readStoredHeight());
  let dragging = $state(false);
  let dragStartY = 0;
  let dragStartHeight = 0;

  const dialect = $derived<Dialect>(connections.active?.engine ?? 'sqlite');
  const maxEditorHeight = $derived(
    bodyHeight <= 0
      ? Number.MAX_SAFE_INTEGER
      : Math.max(MIN_EDITOR_HEIGHT, bodyHeight - MIN_RESULTS_HEIGHT),
  );
  const visibleEditorHeight = $derived(Math.min(editorHeight, maxEditorHeight));

  interface QueryError {
    code: string;
    message: string;
  }

  /** Per-tab results so flipping between query tabs keeps each grid. */
  interface Snapshot {
    result: QueryResponse | null;
    error: QueryError | null;
    selectedIndex: number;
  }

  let running = $state(false);
  let result = $state<QueryResponse | null>(null);
  let error = $state<QueryError | null>(null);
  let selectedIndex = $state(0);
  /** Dismissal only hides the strip; the last outcome stays known. */
  let outcomeHidden = $state(false);

  /** Only the newest request may write state; a tab switch cancels older ones. */
  let requestId = 0;
  let activeTabId = untrack(() => tab.id);

  const connectionId = $derived(connections.activeId);
  const sql = $derived(tab.sql ?? '');
  const hasSql = $derived(sql.trim().length > 0);
  const canRun = $derived(hasSql && !running && connectionId !== null);

  /** "1 statement · 8 rows · 12 ms" for the success strip and the announcer. */
  function summarizeRun(response: QueryResponse): string {
    const count = response.statements.length;
    const rows = response.statements.reduce((total, item) => total + item.row_count, 0);
    const parts = [`${formatNumber(count)} ${count === 1 ? 'statement' : 'statements'}`];
    if (rows > 0) parts.push(`${formatNumber(rows)} ${rows === 1 ? 'row' : 'rows'}`);
    parts.push(formatDuration(response.duration_ms));
    return parts.join(' · ');
  }

  const successSummary = $derived(result === null ? '' : summarizeRun(result));

  // The error strip is a live alert, so the polite region below covers only the
  // start of a run and its outcome, never the same error twice.
  const announcement = $derived.by(() => {
    if (running) return 'Running query';
    if (error !== null) return '';
    if (result === null) return '';
    return `Query succeeded. ${successSummary}`;
  });

  // Results belong to one tab. They live in a plain map so flipping between
  // tabs keeps each grid, while the editor text stays in the workspace store.
  const snapshots = new Map<string, Snapshot>();

  $effect(() => {
    const id = tab.id;
    if (id === activeTabId) return;

    untrack(() => {
      snapshots.set(activeTabId, { result, error, selectedIndex });
      const saved = snapshots.get(id);
      result = saved?.result ?? null;
      error = saved?.error ?? null;
      selectedIndex = saved?.selectedIndex ?? 0;
    });

    requestId += 1;
    running = false;
    outcomeHidden = false;
    activeTabId = id;
  });

  function defaultStatementIndex(statements: StatementResult[]): number {
    for (let index = statements.length - 1; index >= 0; index -= 1) {
      if (statements[index].columns.length > 0) return index;
    }
    return Math.max(statements.length - 1, 0);
  }

  function toQueryError(caught: unknown): QueryError {
    if (caught instanceof ApiError) return { code: caught.code, message: caught.message };
    return { code: 'Error', message: errorMessage(caught) };
  }

  /**
   * A query may create, drop or alter tables, so keep the sidebar in sync.
   * This runs even when the request failed: earlier statements in a script
   * may already have changed the schema.
   */
  function refreshTables(id: number): void {
    if (connections.active?.engine === 'redis') return;
    // Column names in the editor's completion come from the same schema.
    columns.invalidate(id);
    if (connections.activeId !== id) {
      // The user moved to another connection while the query ran. Do not show
      // this tree in the sidebar, just make sure the next visit refetches it.
      catalog.invalidate(id);
      return;
    }
    void catalog.load(id, true);
  }

  async function run(query: string): Promise<void> {
    const text = query.trim();
    const id = connectionId;
    if (text === '' || id === null || running) return;

    const request = ++requestId;
    running = true;
    error = null;
    outcomeHidden = false;

    try {
      const response = await runQuery(id, text, QUERY_LIMIT);
      if (request !== requestId) return;
      result = response;
      selectedIndex = defaultStatementIndex(response.statements);
    } catch (caught) {
      if (request !== requestId) return;
      error = toQueryError(caught);
    } finally {
      if (request === requestId) running = false;
      refreshTables(id);
    }
  }

  function retry(): void {
    void run(sql);
  }

  function clear(): void {
    requestId += 1;
    running = false;
    result = null;
    error = null;
    outcomeHidden = false;
    selectedIndex = 0;
    workspace.patchTab(tab.id, { sql: '' });
  }

  function handleChange(value: string): void {
    workspace.patchTab(tab.id, { sql: value });
  }

  function setEditorHeight(next: number): void {
    editorHeight = Math.round(
      Math.min(Math.max(next, MIN_EDITOR_HEIGHT), maxEditorHeight),
    );
  }

  function persistEditorHeight(): void {
    try {
      window.localStorage.setItem(EDITOR_HEIGHT_KEY, String(editorHeight));
    } catch {
      // Storage can be disabled; resizing still works for this session.
    }
  }

  function startDrag(event: PointerEvent): void {
    if (event.button !== 0) return;
    dragging = true;
    dragStartY = event.clientY;
    dragStartHeight = visibleEditorHeight;
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  function moveDrag(event: PointerEvent): void {
    if (!dragging) return;
    setEditorHeight(dragStartHeight + (event.clientY - dragStartY));
  }

  function endDrag(event: PointerEvent): void {
    if (!dragging) return;
    dragging = false;

    const node = event.currentTarget as HTMLElement;
    if (node.hasPointerCapture(event.pointerId)) {
      node.releasePointerCapture(event.pointerId);
    }
    persistEditorHeight();
  }

  function resetEditorHeight(): void {
    setEditorHeight(DEFAULT_EDITOR_HEIGHT);
    persistEditorHeight();
  }

  function handleSplitterKey(event: KeyboardEvent): void {
    let next: number | null = null;

    if (event.key === 'ArrowUp') next = visibleEditorHeight - RESIZE_STEP;
    else if (event.key === 'ArrowDown') next = visibleEditorHeight + RESIZE_STEP;
    else if (event.key === 'Home') next = MIN_EDITOR_HEIGHT;
    else if (event.key === 'End') next = maxEditorHeight;

    if (next === null) return;

    event.preventDefault();
    setEditorHeight(next);
    persistEditorHeight();
  }

  // Toolbar actions of the tab that is open right now.
  $effect(() => {
    const cleanups = [
      registerShortcut('clearQuery', clear, { active: () => hasSql }),
      registerShortcut('refresh', retry, { active: () => error !== null && canRun }),
      registerShortcut('dismiss', () => (outcomeHidden = true), {
        active: () => !outcomeHidden && (error !== null || result !== null),
      }),
    ];

    return () => {
      for (const cleanup of cleanups) cleanup();
    };
  });
</script>

<div
  class="flex h-full min-h-0 flex-col overflow-hidden bg-bg"
  role="tabpanel"
  aria-label={tab.title}
>
  <div class="flex h-[46px] shrink-0 items-center gap-2.5 border-b border-border bg-surface px-4">
    <Badge tone="accent" label="SQL" />
    <span class="text-[13px] font-medium">Query</span>
    <span class="flex-1"></span>

    {#if running}
      <span
        class="mono hidden items-center gap-1.5 text-[11px] text-muted md:flex"
        title="Query in progress"
        in:fadeIn
        out:fadeOut
      >
        <Spinner size={11} />
        Running
      </span>
    {:else if error !== null}
      <span
        class="mono hidden items-center gap-1 text-[11px] font-medium text-bad md:flex"
        title="The last run failed"
        in:fadeIn
        out:fadeOut
      >
        <Icon name="alert" size={12} />
        Failed
      </span>
    {:else if result !== null}
      <span
        class="mono hidden items-center gap-1 text-[11px] font-medium text-ok md:flex"
        title="The last run finished without errors"
        in:fadeIn
        out:fadeOut
      >
        <Icon name="check" size={12} />
        Succeeded &middot; {formatDuration(result.duration_ms)}
      </span>
    {/if}
    <span
      class="mono hidden text-[11px] text-faint sm:inline"
      title="Runs the selection when there is one, otherwise the whole query"
    >
      {shortcutLabel('runQuery')}
    </span>

    <Button
      variant="ghost"
      disabled={!hasSql}
      title={shortcutTitle('clearQuery', 'Clear the query')}
      onclick={clear}>Clear</Button
    >
    <Button
      variant="primary"
      ariaLabel="Run query"
      title={shortcutTitle('runQuery', 'Run query')}
      disabled={!canRun}
      loading={running}
      onclick={() => void run(sql)}
    >
      {#if !running}
        <Icon name="play" size={13} />
      {/if}
      Run
    </Button>
  </div>

  <p class="sr-only" role="status" aria-live="polite">{announcement}</p>

  <div class="flex min-h-0 flex-1 flex-col" bind:clientHeight={bodyHeight}>
    <div
      class="shrink-0 overflow-hidden border-b border-border px-4 py-3"
      style="height: {visibleEditorHeight}px"
    >
      <SqlEditor
        {dialect}
        value={sql}
        {connectionId}
        class="h-full"
        onchange={handleChange}
        onrun={(value) => void run(value)}
      />
    </div>

    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
    <div
      class="group relative flex h-[9px] w-full shrink-0 cursor-row-resize items-center justify-center border-b border-border bg-surface transition-colors hover:bg-raised focus-visible:bg-raised {dragging
        ? 'bg-raised'
        : ''}"
      role="separator"
      aria-orientation="horizontal"
      aria-label="Resize query editor"
      aria-valuenow={Math.round(visibleEditorHeight)}
      aria-valuemin={MIN_EDITOR_HEIGHT}
      aria-valuemax={Math.round(maxEditorHeight)}
      tabindex="0"
      title="Drag to resize the editor. Double-click to reset."
      onpointerdown={startDrag}
      onpointermove={moveDrag}
      onpointerup={endDrag}
      onpointercancel={endDrag}
      onkeydown={handleSplitterKey}
      ondblclick={resetEditorHeight}
    >
      <span
        class="h-[2px] w-9 rounded-full bg-border transition-colors group-hover:bg-accent group-focus-visible:bg-accent {dragging
          ? 'bg-accent'
          : ''}"
      ></span>
    </div>

    <!-- Each strip adds or removes a row above the grid: the wrapper slides its
         height so the result area grows and shrinks, the content fades. -->
    {#if running}
      <div class="shrink-0" in:slideIn out:slideOut>
        <div
          class="flex shrink-0 items-center gap-2 border-b border-border bg-surface px-4 py-2 text-muted"
          in:flyIn={{ y: -4 }}
          out:fadeOut
        >
          <Spinner size={12} />
          <p class="text-[12px] leading-relaxed">Running query</p>
        </div>
      </div>
    {:else if error !== null && !outcomeHidden}
      <div class="shrink-0" in:slideIn out:slideOut>
        <div
          class="flex shrink-0 items-start gap-2 border-b border-bad/40 bg-bad/10 px-4 py-2 text-bad"
          role="alert"
          in:flyIn={{ y: -4 }}
          out:fadeOut
        >
          <Icon name="alert" size={14} class="mt-0.5" />
          <div class="min-w-0 flex-1">
            <p class="text-[12px] font-semibold">Query failed</p>
            <p class="break-words font-mono text-[12px] leading-relaxed text-text">
              {error.message}
            </p>
            {#if error.code !== 'QueryFailed'}
              <p class="text-[11px] text-muted">{error.code}</p>
            {/if}
          </div>
          <Button
            size="sm"
            variant="danger"
            disabled={!canRun}
            title={shortcutTitle('refresh', 'Retry the query')}
            onclick={retry}>Retry</Button
          >
          <IconButton
            ariaLabel="Dismiss error"
            title={shortcutTitle('dismiss', 'Dismiss error')}
            icon="x"
            size="sm"
            onclick={() => (outcomeHidden = true)}
          />
        </div>
      </div>
    {:else if result !== null && !outcomeHidden}
      <div class="shrink-0" in:slideIn out:slideOut>
        <div
          class="flex shrink-0 items-center gap-2 border-b border-ok/40 bg-ok/10 px-4 py-2 text-ok"
          in:flyIn={{ y: -4 }}
          out:fadeOut
        >
          <Icon name="check" size={14} />
          <p class="min-w-0 flex-1 text-[12px] leading-relaxed">
            <span class="font-semibold">Query succeeded</span>
            <span> &middot; {successSummary}</span>
          </p>
          <IconButton
            ariaLabel="Dismiss result summary"
            title={shortcutTitle('dismiss', 'Dismiss result summary')}
            icon="x"
            size="sm"
            onclick={() => (outcomeHidden = true)}
          />
        </div>
      </div>
    {/if}

    <div class="flex min-h-0 flex-1 flex-col">
      <!-- The region swaps between empty states and the grid in place. It fades
           in only: an outro would keep both blocks in the flex row for a frame. -->
      {#if result === null}
        <div class="flex flex-1 items-center justify-center" in:fadeIn>
          <EmptyState
            icon="code"
            title="No results yet"
            description="Write a statement above and press Ctrl/Cmd + Enter, or use Run."
          />
        </div>
      {:else if result.statements.length === 0}
        <div class="flex flex-1 items-center justify-center" in:fadeIn>
          <EmptyState
            icon="table"
            title="No rows returned"
            description="The server returned no statements for this query."
          />
        </div>
      {:else}
        <div class="flex min-h-0 flex-1 flex-col" in:fadeIn>
          <ResultGrid
            statements={result.statements}
            {selectedIndex}
            onselect={(index) => (selectedIndex = index)}
          />
        </div>
      {/if}
    </div>
  </div>
</div>
