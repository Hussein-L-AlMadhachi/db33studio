<script lang="ts">
  import { untrack } from 'svelte';
  import { errorMessage } from '../../api/client';
  import { deleteKey, fetchKey, renameKey, setKeyTtl } from '../../api/redis';
  import type { RedisKeyDetail } from '../../api/types';
  import { formatBytes, formatNumber, formatTtl } from '../../format';
  import { fadeIn, fadeOut } from '../../motion';
  import { redisTypeClass, redisTypeLabel } from '../../redisTheme';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import { toast } from '../../stores/toast.svelte';
  import Button from '../ui/Button.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import IconButton from '../ui/IconButton.svelte';
  import Input from '../ui/Input.svelte';
  import Modal from '../ui/Modal.svelte';
  import Spinner from '../ui/Spinner.svelte';
  import CommandBar from './CommandBar.svelte';

  interface Props {
    connectionId: number;
    key: string | null;
    onRenamed: (oldKey: string, newKey: string) => void;
    onDeleted: (key: string) => void;
    onTtlChanged: (key: string, ttlMs: number | null) => void;
  }

  let { connectionId, key, onRenamed, onDeleted, onTtlChanged }: Props = $props();

  const DETAIL_PAGE = 100;

  let detail = $state<RedisKeyDetail | null>(null);
  let loading = $state(false);
  let loadingMore = $state(false);
  let error = $state<string | null>(null);
  let moreError = $state<string | null>(null);
  let refreshTick = $state(0);

  let requestId = 0;

  let renameOpen = $state(false);
  let renameValue = $state('');
  let renameSaving = $state(false);
  let renameError = $state<string | null>(null);

  let ttlOpen = $state(false);
  let ttlValue = $state('');
  let ttlSaving = $state(false);
  let ttlError = $state<string | null>(null);

  let deleteOpen = $state(false);
  let deleteSaving = $state(false);
  let deleteError = $state<string | null>(null);

  const meta = $derived.by(() => {
    if (detail === null) return [];
    return [
      { label: 'TTL', value: detail.ttl_ms === null ? 'no expiry' : formatTtl(detail.ttl_ms) },
      { label: 'Length', value: detail.length === null ? '\u2014' : formatNumber(detail.length) },
      { label: 'Memory', value: formatBytes(detail.memory_bytes) },
      { label: 'Encoding', value: detail.encoding ?? '\u2014' },
    ];
  });

  const renameValid = $derived(
    detail !== null &&
      renameValue.trim() !== '' &&
      renameValue.trim() !== detail.key,
  );
  // Empty is valid: it means "remove the expiry" (same as 0).
  const ttlValid = $derived(
    ttlValue.trim() === '' || /^\d+$/.test(ttlValue.trim()),
  );

  $effect(() => {
    const id = connectionId;
    const target = key;
    const tick = refreshTick;
    untrack(() => {
      void loadFirst(id, target, tick);
    });
  });

  async function loadFirst(id: number, target: string | null, tick: number): Promise<void> {
    const request = ++requestId;
    error = null;
    moreError = null;

    if (target === null || target === '') {
      detail = null;
      loading = false;
      return;
    }

    if (detail !== null && detail.key !== target) detail = null;
    loading = true;

    try {
      const result = await fetchKey(id, { key: target, count: DETAIL_PAGE });
      if (request !== requestId || tick !== refreshTick) return;
      detail = result;
    } catch (caught) {
      if (request !== requestId) return;
      error = errorMessage(caught);
    } finally {
      if (request === requestId) loading = false;
    }
  }

  async function loadMore(): Promise<void> {
    const current = detail;
    if (current === null || !current.has_more || loadingMore) return;

    const request = requestId;
    loadingMore = true;
    moreError = null;

    try {
      const page = await fetchKey(connectionId, {
        key: current.key,
        cursor: current.cursor,
        count: DETAIL_PAGE,
      });
      if (request !== requestId || detail === null || detail.key !== current.key) return;
      detail = {
        ...detail,
        entries: [...detail.entries, ...page.entries],
        has_more: page.has_more,
        cursor: page.cursor,
        length: page.length ?? detail.length,
      };
    } catch (caught) {
      if (request !== requestId) return;
      moreError = errorMessage(caught);
    } finally {
      if (request === requestId) loadingMore = false;
    }
  }

  function refresh(): void {
    refreshTick += 1;
  }

  function openRename(): void {
    if (detail === null) return;
    renameValue = detail.key;
    renameError = null;
    renameOpen = true;
  }

  function openTtl(): void {
    if (detail === null) return;
    ttlValue =
      detail.ttl_ms === null ? '' : String(Math.max(1, Math.round(detail.ttl_ms / 1000)));
    ttlError = null;
    ttlOpen = true;
  }

  function openDelete(): void {
    if (detail === null) return;
    deleteError = null;
    deleteOpen = true;
  }

  async function confirmRename(): Promise<void> {
    const current = detail;
    if (current === null || !renameValid) return;
    const nextKey = renameValue.trim();

    renameSaving = true;
    renameError = null;
    try {
      await renameKey(connectionId, current.key, nextKey);
      renameOpen = false;
      toast.ok(`Renamed ${current.key} to ${nextKey}`);
      onRenamed(current.key, nextKey);
    } catch (caught) {
      renameError = errorMessage(caught);
    } finally {
      renameSaving = false;
    }
  }

  async function confirmTtl(): Promise<void> {
    const current = detail;
    if (current === null || !ttlValid) return;
    const seconds = ttlValue.trim() === '' ? 0 : Number.parseInt(ttlValue.trim(), 10);

    ttlSaving = true;
    ttlError = null;
    try {
      await setKeyTtl(connectionId, current.key, seconds);
      ttlOpen = false;
      toast.ok(
        seconds <= 0
          ? `Removed the expiry from ${current.key}`
          : `TTL set to ${formatTtl(seconds * 1000)}`,
      );
      onTtlChanged(current.key, seconds > 0 ? seconds * 1000 : null);
      refreshTick += 1;
    } catch (caught) {
      ttlError = errorMessage(caught);
    } finally {
      ttlSaving = false;
    }
  }

  async function confirmDelete(): Promise<void> {
    const current = detail;
    if (current === null) return;

    deleteSaving = true;
    deleteError = null;
    try {
      await deleteKey(connectionId, current.key);
      deleteOpen = false;
      toast.ok(`Deleted ${current.key}`);
      onDeleted(current.key);
    } catch (caught) {
      deleteError = errorMessage(caught);
    } finally {
      deleteSaving = false;
    }
  }

  // Key toolbar actions. The entry pager claims Alt+] over the key list's own
  // load-more whenever this key has more entries to show.
  $effect(() => {
    const cleanups = [
      registerShortcut('refresh', refresh),
      registerShortcut('renameKey', openRename, { active: () => detail !== null }),
      registerShortcut('setTtl', openTtl, { active: () => detail !== null }),
      registerShortcut('deleteKey', openDelete, { active: () => detail !== null }),
      registerShortcut('nextPage', () => void loadMore(), {
        active: () => detail !== null && detail.has_more && !loadingMore,
      }),
    ];

    return () => {
      for (const cleanup of cleanups) cleanup();
    };
  });
</script>

<main class="flex h-full min-h-0 min-w-0 flex-1 flex-col" aria-label="Redis key detail">
  {#if key === null}
    <div class="flex flex-1 items-center justify-center" in:fadeIn out:fadeOut>
      <EmptyState
        icon="key"
        title="Select a key"
        description="Pick a key from the list to inspect its type, TTL and entries."
      />
    </div>
  {:else}
    <header class="shrink-0 space-y-3 border-b border-border px-5 py-4">
      <div class="flex flex-wrap items-center gap-2.5">
        {#if detail !== null}
          <span
            class="mono shrink-0 rounded-[3px] border px-1.5 py-0.5 text-[11px] font-medium {redisTypeClass(
              detail.type,
            )}"
          >
            {redisTypeLabel(detail.type)}
          </span>
        {/if}
        <span class="mono min-w-0 max-w-full truncate text-[16px] font-medium text-text" title={key}>
          {key}
        </span>
        <span class="flex-1"></span>
        <IconButton
          ariaLabel="Refresh key"
          title={shortcutTitle('refresh', 'Refresh key')}
          icon="refresh"
          onclick={refresh}
        />
        <Button
          disabled={detail === null}
          title={shortcutTitle('renameKey', 'Rename key')}
          onclick={openRename}>Rename</Button
        >
        <Button
          disabled={detail === null}
          title={shortcutTitle('setTtl', 'Set the expiry of this key')}
          onclick={openTtl}>Set TTL</Button
        >
        <Button
          class="text-bad"
          disabled={detail === null}
          title={shortcutTitle('deleteKey', 'Delete key')}
          onclick={openDelete}
        >
          Delete
        </Button>
      </div>

      {#if detail !== null}
        <div class="flex flex-wrap gap-x-8 gap-y-2">
          {#each meta as item (item.label)}
            <div class="flex min-w-0 flex-col gap-0.5">
              <span class="text-[11.5px] text-muted">{item.label}</span>
              <span class="mono text-[13px] text-text">{item.value}</span>
            </div>
          {/each}
        </div>
      {/if}
    </header>

    {#if error !== null}
      <div
        class="flex shrink-0 items-start gap-2 border-b border-bad/40 bg-bad/10 px-4 py-2 text-bad"
        role="alert"
        in:fadeIn
        out:fadeOut
      >
        <p class="mono min-w-0 flex-1 break-words text-[12px] leading-relaxed text-text">{error}</p>
        <Button size="sm" variant="danger" onclick={refresh}>Retry</Button>
      </div>
    {/if}

    <div class="min-h-0 flex-1 overflow-auto">
      {#if loading && detail === null}
        <div
          class="flex h-full items-center justify-center text-muted"
          in:fadeIn
          out:fadeOut
        >
          <Spinner size={18} label="Loading key" />
        </div>
      {:else if detail !== null && detail.type === 'none'}
        <div in:fadeIn out:fadeOut>
          <EmptyState
            icon="key"
            title="Key not found"
            description="It may have expired or been deleted while you were looking at it."
          />
        </div>
      {:else if detail !== null}
        <table class="w-full table-fixed border-collapse" in:fadeIn out:fadeOut>
          <thead>
            <tr>
              <th
                class="sticky top-0 z-10 w-[30%] border-b border-border bg-raised px-3.5 py-2 text-left text-[12px] font-medium text-muted"
              >
                {detail.columns[0] ?? ''}
              </th>
              <th
                class="sticky top-0 z-10 border-b border-border bg-raised px-3.5 py-2 text-left text-[12px] font-medium text-muted"
              >
                {detail.columns[1] ?? ''}
              </th>
            </tr>
          </thead>
          <tbody>
            {#each detail.entries as entry, index (index)}
              <tr>
                <td
                  class="mono truncate-cell border-b border-border px-3.5 py-2 align-top text-[12.5px] text-accent"
                  title={entry.a}
                >
                  {entry.a}
                </td>
                <td
                  class="mono whitespace-pre-wrap break-words border-b border-border px-3.5 py-2 align-top text-[12.5px] text-text"
                >
                  {entry.b}
                </td>
              </tr>
            {/each}
            {#if detail.entries.length === 0}
              <tr>
                <td colspan="2" class="px-3.5 py-8 text-center text-[12px] text-muted">
                  This key has no entries.
                </td>
              </tr>
            {/if}
          </tbody>
        </table>

        {#if moreError !== null}
          <div class="m-4 rounded-card border border-bad/40 bg-bad/10 p-3 text-bad" role="alert">
            <p class="mono break-words text-[12px] leading-relaxed text-text">{moreError}</p>
            <Button
              size="sm"
              variant="danger"
              class="mt-2"
              title={shortcutTitle('refresh', 'Retry loading entries')}
              onclick={() => void loadMore()}
            >
              Retry
            </Button>
          </div>
        {/if}
      {/if}
    </div>

    {#if detail !== null && detail.type !== 'none'}
      <div
        class="flex shrink-0 items-center justify-between gap-2 border-t border-border bg-surface px-5 py-2"
      >
        <span class="mono text-[11px] text-muted">
          {formatNumber(detail.entries.length)}
          {detail.entries.length === 1 ? 'entry' : 'entries'} loaded
        </span>
        <span class="flex items-center gap-2">
          {#if loadingMore}
            <Spinner size={12} label="Loading more entries" />
          {/if}
          <Button
            size="sm"
            disabled={!detail.has_more || loadingMore}
            title={shortcutTitle('nextPage', 'Load more entries')}
            onclick={() => void loadMore()}>Load more</Button
          >
        </span>
      </div>
    {/if}

    <CommandBar {connectionId} {key} keyType={detail?.type ?? null} />
  {/if}

  <Modal bind:open={renameOpen} title="Rename key" width={440}>
    <div class="space-y-2">
      <label class="block text-[12px] font-medium text-muted" for="redis-rename-input">
        New key name
      </label>
      <Input
        id="redis-rename-input"
        mono
        bind:value={renameValue}
        invalid={renameError !== null}
        onEnter={() => {
          if (renameValid) void confirmRename();
        }}
      />
      <p class="text-[11.5px] text-muted">
        Renaming is atomic and keeps the value and its TTL.
      </p>
      {#if renameError !== null}
        <p class="mono break-words text-[11.5px] text-bad" role="alert">{renameError}</p>
      {/if}
    </div>
    {#snippet footer()}
      <Button
        disabled={renameSaving}
        title={shortcutTitle('cancel', 'Cancel')}
        onclick={() => (renameOpen = false)}>Cancel</Button
      >
      <Button
        variant="primary"
        loading={renameSaving}
        disabled={!renameValid}
        title="Rename (Enter)"
        onclick={() => void confirmRename()}
      >
        Rename
      </Button>
    {/snippet}
  </Modal>

  <Modal bind:open={ttlOpen} title="Set TTL" width={440}>
    <div class="space-y-2">
      <label class="block text-[12px] font-medium text-muted" for="redis-ttl-input">
        Expiry in seconds
      </label>
      <Input
        id="redis-ttl-input"
        type="number"
        mono
        placeholder="3600"
        bind:value={ttlValue}
        invalid={ttlError !== null}
        onEnter={() => {
          if (ttlValid) void confirmTtl();
        }}
      />
      <p class="text-[11.5px] text-muted">Leave empty or enter 0 to remove the expiry.</p>
      {#if ttlError !== null}
        <p class="mono break-words text-[11.5px] text-bad" role="alert">{ttlError}</p>
      {/if}
    </div>
    {#snippet footer()}
      <Button
        disabled={ttlSaving}
        title={shortcutTitle('cancel', 'Cancel')}
        onclick={() => (ttlOpen = false)}>Cancel</Button
      >
      <Button
        variant="primary"
        loading={ttlSaving}
        disabled={!ttlValid}
        title="Set TTL (Enter)"
        onclick={() => void confirmTtl()}
      >
        Set TTL
      </Button>
    {/snippet}
  </Modal>

  <Modal bind:open={deleteOpen} title="Delete key" width={440}>
    <p class="break-words text-[13px] leading-relaxed text-muted">
      Delete key <span class="mono text-text">{detail?.key ?? key}</span>? This cannot be undone.
    </p>
    {#if deleteError !== null}
      <p class="mono mt-2 break-words text-[11.5px] text-bad" role="alert">{deleteError}</p>
    {/if}
    {#snippet footer()}
      <Button
        disabled={deleteSaving}
        title={shortcutTitle('cancel', 'Cancel')}
        onclick={() => (deleteOpen = false)}>Cancel</Button
      >
      <Button variant="danger" loading={deleteSaving} onclick={() => void confirmDelete()}>
        Delete
      </Button>
    {/snippet}
  </Modal>
</main>
