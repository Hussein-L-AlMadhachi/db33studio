<script lang="ts">
  import { untrack } from 'svelte';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import type { Tab } from '../../stores/workspace.svelte';
  import Button from '../ui/Button.svelte';
  import Icon from '../ui/Icon.svelte';
  import Input from '../ui/Input.svelte';
  import Select from '../ui/Select.svelte';
  import type { SelectOption } from '../ui/types';

  interface Props {
    tab: Tab;
    onApply: (patch: Partial<Tab>) => void;
  }

  let { tab, onApply }: Props = $props();

  const limitOptions: SelectOption[] = [
    { value: '50', label: '50' },
    { value: '100', label: '100' },
    { value: '250', label: '250' },
    { value: '500', label: '500' },
    { value: '1000', label: '1000' },
  ];

  let where = $state(untrack(() => tab.where ?? ''));
  let orderBy = $state(untrack(() => tab.orderBy ?? ''));
  let limit = $state(untrack(() => String(tab.limit ?? 100)));

  // The tab is the source of truth: FK navigation and tab switches rewrite it.
  $effect(() => {
    where = tab.where ?? '';
    orderBy = tab.orderBy ?? '';
    limit = String(tab.limit ?? 100);
  });

  function apply(): void {
    const parsed = Number.parseInt(limit, 10);
    onApply({
      where: where.trim() || undefined,
      orderBy: orderBy.trim() || undefined,
      limit: Number.isFinite(parsed) ? parsed : 100,
      offset: 0,
    });
  }

  $effect(() => registerShortcut('submit', apply));
</script>

<div class="flex shrink-0 flex-wrap items-center gap-2 border-b border-border bg-surface px-4 py-2">
  <span class="mono text-[12px] text-accent">WHERE</span>
  <Input
    bind:value={where}
    mono
    class="min-w-[200px] flex-1 basis-[240px]"
    ariaLabel="Filter (SQL WHERE clause)"
    placeholder="status <> 'cancelled'"
    onEnter={apply}
  />
  <span class="mono text-[12px] text-accent">ORDER BY</span>
  <Input
    bind:value={orderBy}
    mono
    class="min-w-[160px] flex-1 basis-[160px]"
    ariaLabel="Order by (SQL ORDER BY clause)"
    placeholder="created_at DESC"
    onEnter={apply}
  />
  <span class="mono text-[12px] text-accent">LIMIT</span>
  <Select
    bind:value={limit}
    options={limitOptions}
    ariaLabel="Row limit"
    mono
    class="w-[84px] shrink-0"
  />
  <Button variant="primary" onclick={apply} title={shortcutTitle('submit', 'Apply filters')}
    >Apply</Button
  >
  <span
    class="text-faint"
    title="WHERE and ORDER BY are raw SQL fragments sent to the database as-is"
  >
    <Icon name="code" size={13} />
    <span class="sr-only">
      WHERE and ORDER BY are raw SQL fragments sent to the database as-is
    </span>
  </span>
</div>
