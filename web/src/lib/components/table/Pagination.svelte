<script lang="ts">
  import { formatDuration, formatNumber } from '../../format';
  import { FAST, fadeIn, fadeOut } from '../../motion';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import IconButton from '../ui/IconButton.svelte';
  import Spinner from '../ui/Spinner.svelte';

  interface Props {
    total: number;
    returned: number;
    limit: number;
    offset: number;
    durationMs: number | null;
    loading: boolean;
    onPrev: () => void;
    onNext: () => void;
  }

  let { total, returned, limit, offset, durationMs, loading, onPrev, onNext }: Props =
    $props();

  const safeLimit = $derived(limit > 0 ? limit : 100);
  const pageCount = $derived(Math.max(1, Math.ceil(total / safeLimit)));
  const page = $derived(Math.floor(offset / safeLimit) + 1);
  const prevDisabled = $derived(offset <= 0);
  const nextDisabled = $derived(offset + safeLimit >= total);

  $effect(() => {
    const cleanups = [
      registerShortcut('previousPage', onPrev, { active: () => !prevDisabled }),
      registerShortcut('nextPage', onNext, { active: () => !nextDisabled }),
    ];

    return () => {
      for (const cleanup of cleanups) cleanup();
    };
  });
</script>

<footer
  class="flex h-[34px] shrink-0 items-center gap-3.5 border-t border-border bg-surface px-4 text-[12px] text-muted"
>
  <span>{formatNumber(returned)} of {formatNumber(total)} {total === 1 ? 'row' : 'rows'}</span>
  <span class="mono">{formatDuration(durationMs)}</span>
  {#if loading}
    <span class="inline-flex shrink-0" in:fadeIn={FAST} out:fadeOut>
      <Spinner size={11} label="Loading rows" />
    </span>
  {/if}
  <span class="flex-1"></span>
  <IconButton
    ariaLabel="Previous page"
    title={shortcutTitle('previousPage', 'Previous page')}
    icon="chevron-left"
    size="sm"
    disabled={prevDisabled}
    onclick={onPrev}
  />
  <span>Page {page} of {pageCount}</span>
  <IconButton
    ariaLabel="Next page"
    title={shortcutTitle('nextPage', 'Next page')}
    icon="chevron-right"
    size="sm"
    disabled={nextDisabled}
    onclick={onNext}
  />
</footer>
