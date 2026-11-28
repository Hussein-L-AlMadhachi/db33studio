<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import Button from './lib/components/ui/Button.svelte';
  import EmptyState from './lib/components/ui/EmptyState.svelte';
  import Spinner from './lib/components/ui/Spinner.svelte';
  import ToastHost from './lib/components/ui/ToastHost.svelte';
  import ConnectionRail from './lib/components/layout/ConnectionRail.svelte';
  import JumpSearch from './lib/components/layout/JumpSearch.svelte';
  import TitleBar from './lib/components/layout/TitleBar.svelte';
  import ObjectTree from './lib/components/schema/ObjectTree.svelte';
  import TabsBar from './lib/components/workspace/TabsBar.svelte';
  import WelcomeEmpty from './lib/components/workspace/WelcomeEmpty.svelte';
  import ConnectionView from './lib/components/connections/ConnectionView.svelte';
  import TableTab from './lib/components/table/TableTab.svelte';
  import QueryTab from './lib/components/query/QueryTab.svelte';
  import RedisBrowser from './lib/components/redis/RedisBrowser.svelte';
  import { catalog } from './lib/stores/catalog.svelte';
  import { connections } from './lib/stores/connections.svelte';
  import { layout } from './lib/stores/layout.svelte';
  import { theme } from './lib/stores/theme.svelte';
  import { workspace } from './lib/stores/workspace.svelte';
  import { installShortcuts, registerShortcut } from './lib/shortcuts';
  import { sideIn, sideOut } from './lib/motion';

  let jumpOpen = $state(false);

  const activeConnection = $derived(connections.active);
  const activeTab = $derived(workspace.activeTab);
  const booting = $derived(connections.loading && connections.list.length === 0);
  const bootError = $derived(
    connections.error !== null && connections.list.length === 0,
  );

  /** Moves the tab selection, wrapping around the strip. */
  function stepTab(delta: number): void {
    const tabs = workspace.tabs;
    const index = tabs.findIndex((tab) => tab.id === workspace.activeTabId);
    if (index < 0 || tabs.length < 2) return;

    const next = tabs[(index + delta + tabs.length) % tabs.length];
    if (next !== undefined) workspace.setActiveTab(next.id);
  }

  const onWorkspace = (): boolean =>
    !workspace.showConnections && workspace.activeTabId !== null;

  onMount(() => {
    theme.init();
    void connections.load();

    const cleanups = [
      installShortcuts(),
      registerShortcut('jump', () => (jumpOpen = true), { global: true }),
      registerShortcut('toggleSidebar', () => layout.toggleSidebar(), { global: true }),
      registerShortcut('toggleTheme', () => theme.toggle(), { global: true }),
      registerShortcut(
        'openConnections',
        () => workspace.openConnectionView(connections.activeId),
        { global: true },
      ),
      registerShortcut('newConnection', () => workspace.openConnectionView(null), {
        global: true,
      }),
      registerShortcut(
        'newQuery',
        () => {
          workspace.setShowConnections(false);
          workspace.openQuery();
        },
        { global: true },
      ),
      registerShortcut(
        'closeTab',
        () => {
          const id = workspace.activeTabId;
          if (id !== null) workspace.closeTab(id);
        },
        { active: onWorkspace, global: true },
      ),
      // Alt+Arrow is swallowed even when there is nothing to switch to, so it
      // never reaches the browser as "back" while the strip is on screen.
      registerShortcut(
        'previousTab',
        () => {
          if (onWorkspace()) stepTab(-1);
        },
        { global: true },
      ),
      registerShortcut(
        'nextTab',
        () => {
          if (onWorkspace()) stepTab(1);
        },
        { global: true },
      ),
    ];

    return () => {
      for (const cleanup of cleanups) cleanup();
    };
  });


  // A connection switch swaps both the persisted tabs and the visible schema tree.
  $effect(() => {
    const id = connections.activeId;
    const connection = untrack(() => connections.active);

    if (id === null || connection === null || connection.engine === 'redis') {
      workspace.resetForConnection();
      catalog.clear();
      return;
    }
    void workspace.restore(id);
    void catalog.load(id);
  });
</script>

<div class="flex h-full flex-col overflow-hidden bg-bg text-text">
  {#if booting}
    <div class="flex flex-1 items-center justify-center text-muted">
      <Spinner size={18} label="Loading connections" />
    </div>
  {:else if bootError}
    <div class="flex flex-1 items-center justify-center">
      <EmptyState
        icon="alert"
        title="Cannot reach the backend"
        description={connections.error ?? 'The connections request failed.'}
      >
        {#snippet action()}
          <Button onclick={() => void connections.load()}>Try again</Button>
        {/snippet}
      </EmptyState>
    </div>
  {:else if workspace.showConnections || connections.list.length === 0}
    <ConnectionView />
  {:else}
    <TitleBar
      connection={activeConnection}
      onOpenConnections={() => workspace.openConnectionView(connections.activeId)}
      onOpenSearch={() => (jumpOpen = true)}
    />

    <div class="flex min-h-0 flex-1">
      <ConnectionRail onNewConnection={() => workspace.openConnectionView(null)} />

      {#if activeConnection && activeConnection.engine === 'redis'}
        <div class="min-h-0 min-w-0 flex-1">
          <RedisBrowser connection={activeConnection} />
        </div>
      {:else}
        {#if !layout.sidebarCollapsed}
          <!-- basis-auto + explicit width so sideIn/sideOut can drive the column width. -->
          <div
            class="flex min-h-0 w-[248px] min-w-[220px] max-w-[280px] shrink grow basis-auto"
            in:sideIn={{ side: 'left' }}
            out:sideOut={{ side: 'left' }}
          >
            <ObjectTree connection={activeConnection} />
          </div>
        {/if}

        <main class="flex min-h-0 min-w-0 grow-[999] shrink basis-[560px] flex-col">
          <TabsBar />
          <div class="min-h-0 flex-1 overflow-hidden">
            {#if activeTab === null}
              <WelcomeEmpty />
            {:else if activeTab.kind === 'table'}
              <TableTab tab={activeTab} />
            {:else}
              <QueryTab tab={activeTab} />
            {/if}
          </div>
        </main>
      {/if}
    </div>

    <JumpSearch bind:open={jumpOpen} />
  {/if}

  <ToastHost />
</div>
