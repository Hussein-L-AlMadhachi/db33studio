<script lang="ts">
  import { untrack } from 'svelte';
  import { errorMessage } from '../../api/client';
  import { scanKeys } from '../../api/redis';
  import type {
    Connection,
    RedisKeySummary,
    RedisKeysResponse,
    RedisType,
  } from '../../api/types';
  import KeyDetail from './KeyDetail.svelte';
  import KeyList from './KeyList.svelte';
  import { sideIn, sideOut } from '../../motion';
  import { layout } from '../../stores/layout.svelte';

  interface Props {
    connection: Connection;
  }

  let { connection }: Props = $props();

  const PAGE_SIZE = 200;
  // A SCAN page can come back short even when more matches exist, because
  // MATCH/type filtering happens after the bucket walk. Keep walking a few
  // pages so the first page is reasonably full, then let Load more continue.
  const MAX_SCAN_CALLS = 10;

  let keys = $state<RedisKeySummary[]>([]);
  let pattern = $state('*');
  let typeFilter = $state<RedisType | null>(null);
  let cursor = $state('0');
  let selectedKey = $state<string | null>(null);
  let loading = $state(false);
  let loadingMore = $state(false);
  let error = $state<string | null>(null);
  let totalKeys = $state<number | null>(null);
  let usedMemory = $state<string | null>(null);
  let version = $state<string | null>(null);

  let activeConnectionId = -1;
  let requestId = 0;

  // Type filtering is instant on the already loaded pages; fresh scans also
  // pass the type so the server drops other types before they reach the UI.
  const visibleKeys = $derived(
    typeFilter === null
      ? keys
      : keys.filter((entry) => entry.type === typeFilter),
  );

  $effect(() => {
    const id = connection.id;
    if (id === activeConnectionId) return;
    untrack(() => {
      activeConnectionId = id;
      resetForConnection();
      void loadPage(true, true);
    });
  });

  function resetForConnection(): void {
    requestId += 1;
    keys = [];
    pattern = '*';
    typeFilter = null;
    cursor = '0';
    selectedKey = null;
    error = null;
    totalKeys = null;
    usedMemory = null;
    version = null;
    loading = false;
    loadingMore = false;
  }

  function reload(): void {
    requestId += 1;
    keys = [];
    cursor = '0';
    error = null;
    loading = false;
    loadingMore = false;
    void loadPage(true);
  }

  async function loadPage(reset: boolean, selectFirst = false): Promise<void> {
    const connectionId = connection.id;
    const request = ++requestId;
    const match = pattern;
    const filter = typeFilter;
    let nextCursor = reset ? '0' : cursor;

    if (reset) loading = true;
    else loadingMore = true;
    error = null;

    try {
      const collected: RedisKeySummary[] = [];
      let meta: RedisKeysResponse | null = null;

      for (let attempt = 0; attempt < MAX_SCAN_CALLS; attempt += 1) {
        const page = await scanKeys(connectionId, {
          pattern: match,
          type: filter,
          cursor: nextCursor,
          count: PAGE_SIZE,
        });
        if (request !== requestId) return;

        meta = page;
        collected.push(...page.keys);
        nextCursor = page.cursor;
        if (nextCursor === '0' || collected.length >= PAGE_SIZE) break;
      }

      if (meta !== null) {
        totalKeys = meta.total_keys;
        usedMemory = meta.used_memory_human;
        version = meta.version;
      }

      const next = reset ? [] : [...keys];
      const seen = new Set(next.map((entry) => entry.key));
      for (const entry of collected) {
        if (seen.has(entry.key)) continue;
        seen.add(entry.key);
        next.push(entry);
      }

      keys = next;
      cursor = nextCursor;
      if (reset && selectFirst && selectedKey === null && next.length > 0) {
        selectedKey = next[0].key;
      }
    } catch (caught) {
      if (request !== requestId) return;
      error = errorMessage(caught);
    } finally {
      if (request === requestId) {
        loading = false;
        loadingMore = false;
      }
    }
  }

  function applyPattern(next: string): void {
    pattern = next;
    reload();
  }

  function applyTypeFilter(next: RedisType | null): void {
    typeFilter = next;
    reload();
  }

  function handleRenamed(oldKey: string, newKey: string): void {
    keys = keys.map((entry) =>
      entry.key === oldKey ? { ...entry, key: newKey } : entry,
    );
    selectedKey = newKey;
    reload();
  }

  function handleTtlChanged(key: string, ttlMs: number | null): void {
    keys = keys.map((entry) => (entry.key === key ? { ...entry, ttl_ms: ttlMs } : entry));
  }

  function handleDeleted(key: string): void {
    if (selectedKey === key) selectedKey = null;
    reload();
  }
</script>

<div class="flex h-full min-h-0 min-w-0 flex-1">
  {#if !layout.sidebarCollapsed}
    <!-- Same reveal as the SQL sidebar: the wrapper owns the animating width. -->
    <div
      class="flex min-h-0 w-[352px] shrink-0"
      in:sideIn={{ side: 'left' }}
      out:sideOut={{ side: 'left' }}
    >
      <KeyList
        keys={visibleKeys}
        {pattern}
        {typeFilter}
        {selectedKey}
        {cursor}
        {loading}
        {loadingMore}
        {error}
        {totalKeys}
        {usedMemory}
        {version}
        onApplyPattern={applyPattern}
        onFilter={applyTypeFilter}
        onSelect={(key) => (selectedKey = key)}
        onLoadMore={() => void loadPage(false)}
        onRetry={reload}
      />
    </div>
  {/if}
  <KeyDetail
    connectionId={connection.id}
    key={selectedKey}
    onRenamed={handleRenamed}
    onTtlChanged={handleTtlChanged}
    onDeleted={handleDeleted}
  />
</div>
