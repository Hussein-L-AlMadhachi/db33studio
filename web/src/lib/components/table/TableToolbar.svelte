<script lang="ts">
  import { formatNumber } from '../../format';
  import { fadeIn } from '../../motion';
  import { shortcutTitle } from '../../shortcuts';
  import { layout } from '../../stores/layout.svelte';
  import type { Tab, TableView } from '../../stores/workspace.svelte';
  import Button from '../ui/Button.svelte';
  import Icon from '../ui/Icon.svelte';
  import IconButton from '../ui/IconButton.svelte';
  import SegmentedControl from '../ui/SegmentedControl.svelte';
  import type { SelectOption } from '../ui/types';

  interface Props {
    tab: Tab;
    totalRows: number | null;
    loading: boolean;
    canExport: boolean;
    onRefresh: () => void;
    onExport: () => void;
    onViewChange: (view: TableView) => void;
  }

  let {
    tab,
    totalRows,
    loading,
    canExport,
    onRefresh,
    onExport,
    onViewChange,
  }: Props = $props();

  const viewOptions: SelectOption[] = [
    { value: 'data', label: 'Data', title: shortcutTitle('showData', 'Show rows') },
    {
      value: 'structure',
      label: 'Structure',
      title: shortcutTitle('showStructure', 'Show columns, keys and DDL'),
    },
  ];

  const view = $derived<TableView>(tab.view === 'structure' ? 'structure' : 'data');

  function changeView(next: string): void {
    if (next === 'data' || next === 'structure') onViewChange(next);
  }
</script>

<div class="flex shrink-0 flex-wrap items-center gap-3 border-b border-border px-4 py-2.5">
  <div class="flex items-baseline gap-2">
    {#if tab.schema}
      <span class="mono text-[12px] text-muted" in:fadeIn>{tab.schema}.</span>
    {/if}
    <span class="text-[15px] font-semibold">{tab.table ?? tab.title}</span>
    {#if totalRows !== null}
      <span class="text-[12px] text-muted" in:fadeIn
        >{formatNumber(totalRows)} {totalRows === 1 ? 'row' : 'rows'}</span
      >
    {/if}
  </div>

  <SegmentedControl
    value={view}
    options={viewOptions}
    ariaLabel="Table view"
    onchange={changeView}
  />

  <div class="flex-1"></div>

  {#if view === 'data'}
    <IconButton
      icon="panel"
      variant={layout.inspectorCollapsed ? 'ghost' : 'default'}
      ariaLabel={layout.inspectorCollapsed ? 'Show row inspector' : 'Hide row inspector'}
      title={shortcutTitle(
        'toggleInspector',
        `${layout.inspectorCollapsed ? 'Show' : 'Hide'} row inspector`,
      )}
      pressed={!layout.inspectorCollapsed}
      onclick={() => layout.toggleInspector()}
    />
  {/if}
  <Button title={shortcutTitle('refresh', `Refresh ${view}`)} onclick={onRefresh}>
    <Icon name="refresh" size={14} class={loading ? 'animate-spin' : ''} />
    Refresh
  </Button>
  <Button
    title={shortcutTitle(
      'export',
      view === 'structure' ? 'Export DDL' : 'Export rows as CSV',
    )}
    disabled={!canExport}
    onclick={onExport}
  >
    <Icon name="download" size={14} />
    Export
  </Button>
</div>
