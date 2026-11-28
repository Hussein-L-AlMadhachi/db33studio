<script lang="ts">
  import type { RedisKeySummary, RedisType } from '../../api/types';
  import {
    formatNumber,
    formatTtl,
    groupRedisKeys,
    redisKeyLabel,
  } from '../../format';
  import { FAST, fadeIn, fadeOut, reorder } from '../../motion';
  import { redisTypeClass, redisTypeLabel } from '../../redisTheme';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import Button from '../ui/Button.svelte';
  import Icon from '../ui/Icon.svelte';
  import IconButton from '../ui/IconButton.svelte';
  import Spinner from '../ui/Spinner.svelte';

  interface Props {
    keys: RedisKeySummary[];
    pattern: string;
    typeFilter: RedisType | null;
    selectedKey: string | null;
    cursor: string;
    loading: boolean;
    loadingMore: boolean;
    error: string | null;
    totalKeys: number | null;
    usedMemory: string | null;
    version: string | null;
    onApplyPattern: (pattern: string) => void;
    onFilter: (type: RedisType | null) => void;
    onSelect: (key: string) => void;
    onLoadMore: () => void;
    onRetry: () => void;
  }

  let {
    keys,
    pattern,
    typeFilter,
    selectedKey,
    cursor,
    loading,
    loadingMore,
    error,
    totalKeys,
    usedMemory,
    version,
    onApplyPattern,
    onFilter,
    onSelect,
    onLoadMore,
    onRetry,
  }: Props = $props();

  const FILTERS: Array<{ label: string; value: RedisType | null }> = [
    { label: 'ALL', value: null },
    { label: 'HASH', value: 'hash' },
    { label: 'STRING', value: 'string' },
    { label: 'LIST', value: 'list' },
    { label: 'SET', value: 'set' },
    { label: 'ZSET', value: 'zset' },
    { label: 'STREAM', value: 'stream' },
  ];

  let draft = $state('*');
  let collapsed = $state<Set<string>>(new Set());

  // The parent owns the applied pattern; the input only shadows it until Enter.
  $effect(() => {
    draft = pattern;
  });

  // The key detail pane registers its own Alt+] later, so this one only wins
  // while that pane has nothing more to load.
  $effect(() => {
    return registerShortcut('nextPage', onLoadMore, {
      active: () => cursor !== '0' && !loading && !loadingMore,
    });
  });

  const groups = $derived(groupRedisKeys(keys));

  const summary = $derived.by(() => {
    const parts: string[] = [];
    if (totalKeys !== null) parts.push(`${formatNumber(totalKeys)} ${totalKeys === 1 ? 'key' : 'keys'}`);
    if (usedMemory) parts.push(`${memoryLabel(usedMemory)} used`);
    if (version) parts.push(`v${version}`);
    return parts.join(' \u00b7 ');
  });

  function memoryLabel(value: string): string {
    const compact = /^([\d.]+)\s*([KMGTP])$/i.exec(value.trim());
    return compact ? `${compact[1]} ${compact[2].toUpperCase()}B` : value;
  }

  function apply(): void {
    onApplyPattern(draft.trim() === '' ? '*' : draft.trim());
  }

  function toggle(prefix: string): void {
    const next = new Set(collapsed);
    if (next.has(prefix)) next.delete(prefix);
    else next.add(prefix);
    collapsed = next;
  }

  function groupLabel(prefix: string): string {
    return prefix === 'misc' ? 'misc' : `${prefix}:`;
  }

  function ttlLabel(entry: RedisKeySummary): string {
    return entry.ttl_ms === null ? '' : formatTtl(entry.ttl_ms);
  }
</script>

<aside
  class="flex h-full min-h-0 w-[352px] shrink-0 flex-col border-r border-border bg-surface"
  aria-label="Redis keys"
>
  <div class="shrink-0 space-y-2 border-b border-border p-3">
    <div class="flex items-center gap-1.5">
      <div
        class="flex h-[32px] min-w-0 flex-1 items-center gap-2 rounded-control border border-border bg-bg px-2.5 focus-within:border-accent"
      >
        <span class="mono shrink-0 text-[11px] text-accent">MATCH</span>
        <input
          class="mono min-w-0 flex-1 bg-transparent text-[12.5px] text-text outline-none placeholder:text-faint"
          aria-label="Key pattern"
          placeholder="*"
          spellcheck="false"
          autocomplete="off"
          bind:value={draft}
          onkeydown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              apply();
            }
          }}
        />
      </div>
      <IconButton
        ariaLabel="Apply key pattern"
        title="Apply pattern (Enter)"
        icon="check"
        size="sm"
        onclick={apply}
      />
    </div>

    <div class="flex flex-wrap gap-1" role="group" aria-label="Filter keys by type">
      {#each FILTERS as filter (filter.label)}
        {@const active = filter.value === typeFilter}
        <button
          type="button"
          class="mono h-[24px] rounded-[12px] border border-border px-2 text-[10.5px] transition-colors {active
            ? 'bg-accent-bg text-accent'
            : 'text-muted hover:bg-raised hover:text-text'}"
          aria-pressed={active}
          onclick={() => onFilter(filter.value)}
        >
          {filter.label}
        </button>
      {/each}
    </div>

    {#if summary !== ''}
      <p class="mono truncate text-[11px] text-muted" title={summary}>{summary}</p>
    {/if}
  </div>

  <div class="min-h-0 flex-1 overflow-auto p-1.5">
    {#if error !== null}
      <div
        class="m-1.5 rounded-card border border-bad/40 bg-bad/10 p-2.5 text-bad"
        role="alert"
      >
        <p class="mono break-words text-[11.5px] leading-relaxed text-text">{error}</p>
        <Button
          size="sm"
          variant="danger"
          class="mt-2"
          title={shortcutTitle('refresh', 'Retry loading keys')}
          onclick={onRetry}>Retry</Button
        >
      </div>
    {:else if loading}
      <div aria-hidden="true" in:fadeIn out:fadeOut>
        {#each [64, 88, 52, 76, 96, 60, 84, 48, 72] as width, index (index)}
          <div class="mb-1 flex h-[32px] items-center gap-2 px-2">
            <span class="h-[15px] w-[46px] shrink-0 animate-pulse rounded-[3px] bg-raised"></span>
            <span
              class="h-[10px] animate-pulse rounded bg-raised"
              style="width: {width}%"
            ></span>
          </div>
        {/each}
      </div>
      <span class="sr-only" role="status">Loading keys</span>
    {:else if keys.length === 0}
      <p class="px-3 py-8 text-center text-[12px] leading-relaxed text-muted">
        No keys match <span class="mono break-all text-text">{pattern}</span>
      </p>
    {:else}
      {#each groups as group (group.prefix)}
        {@const isCollapsed = collapsed.has(group.prefix)}
        <div class="pb-1">
          <button
            type="button"
            class="mono flex w-full items-center justify-between gap-2 rounded-control px-2 pb-1 pt-2 text-[11.5px] text-muted hover:text-text"
            aria-expanded={!isCollapsed}
            onclick={() => toggle(group.prefix)}
          >
            <span class="flex min-w-0 items-center gap-1">
              <Icon
                name={isCollapsed ? 'chevron-right' : 'chevron-down'}
                size={11}
              />
              <span class="truncate">{groupLabel(group.prefix)}</span>
            </span>
            <span class="tabular shrink-0">{formatNumber(group.keys.length)}</span>
          </button>

          {#if !isCollapsed}
            {#each group.keys as entry (entry.key)}
              {@const selected = entry.key === selectedKey}
              <button
                type="button"
                class="flex h-[32px] w-full items-center gap-2 rounded-control py-0 pl-5 pr-2 text-left transition-colors {selected
                  ? 'bg-accent-bg'
                  : 'hover:bg-raised'}"
                animate:reorder
                in:fadeIn={FAST}
                out:fadeOut
                aria-current={selected ? 'true' : undefined}
                title={entry.key}
                onclick={() => onSelect(entry.key)}
              >
                <span
                  class="mono w-[46px] shrink-0 rounded-[3px] border py-px text-center text-[10px] font-medium {redisTypeClass(
                    entry.type,
                  )}"
                >
                  {redisTypeLabel(entry.type)}
                </span>
                <span class="mono min-w-0 flex-1 truncate text-[12.5px] text-text">
                  {redisKeyLabel(entry)}
                </span>
                <span class="mono shrink-0 text-[11px] text-muted">{ttlLabel(entry)}</span>
              </button>
            {/each}
          {/if}
        </div>
      {/each}
    {/if}
  </div>

  <div
    class="flex shrink-0 items-center justify-between gap-2 border-t border-border px-3 py-2"
  >
    <span class="mono text-[11px] text-muted">SCAN cursor {cursor}</span>
    <span class="flex items-center gap-2">
      {#if loadingMore}
        <Spinner size={12} label="Loading more keys" />
      {/if}
      <Button
        size="sm"
        disabled={cursor === '0' || loading || loadingMore}
        title={shortcutTitle('nextPage', 'Scan the next page of keys')}
        onclick={onLoadMore}
      >
        Load more
      </Button>
    </span>
  </div>
</aside>
