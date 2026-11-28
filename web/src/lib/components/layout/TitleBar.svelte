<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import IconButton from '../ui/IconButton.svelte';
  import ThemeToggle from './ThemeToggle.svelte';
  import { fadeIn, fadeOut } from '../../motion';
  import { connectionAddress } from '../../format';
  import type { Connection } from '../../api/types';
  import { shortcutTitle } from '../../shortcuts';
  import { layout } from '../../stores/layout.svelte';

  interface Props {
    connection: Connection | null;
    onOpenConnections: () => void;
    onOpenSearch: () => void;
  }

  let { connection, onOpenConnections, onOpenSearch }: Props = $props();
</script>

<header
  class="flex h-[48px] shrink-0 items-center gap-3 border-b border-border bg-surface pl-4 pr-3"
>
  <div class="flex shrink-0 items-center gap-2 text-[14px] font-semibold text-text">
    <Icon name="database" size={20} class="text-accent" />
    <span>DB33 Studio</span>
  </div>

  <IconButton
    icon="panel"
    variant={layout.sidebarCollapsed ? 'ghost' : 'default'}
    ariaLabel={layout.sidebarCollapsed ? 'Show sidebar' : 'Hide sidebar'}
    title={shortcutTitle(
      'toggleSidebar',
      `${layout.sidebarCollapsed ? 'Show' : 'Hide'} sidebar`,
    )}
    pressed={!layout.sidebarCollapsed}
    onclick={() => layout.toggleSidebar()}
  />

  {#if connection}
    <button
      type="button"
      in:fadeIn
      out:fadeOut
      onclick={onOpenConnections}
      title={shortcutTitle('openConnections', 'Switch connection')}
      class="flex h-[30px] min-w-0 max-w-[440px] shrink items-center gap-2 rounded-control border border-border bg-raised px-2.5 text-text transition-colors hover:border-accent"
    >
      <span class="h-2 w-2 shrink-0 rounded-full bg-ok" aria-hidden="true"></span>
      <span class="max-w-[160px] truncate text-[13px]">{connection.name}</span>
      <span
        class="font-mono hidden max-w-[240px] truncate text-[12px] text-muted min-[1100px]:inline"
      >
        {connectionAddress(connection)}
      </span>
      <Icon name="chevron-down" size={12} class="text-muted" />
    </button>
  {/if}

  <div class="flex min-w-0 flex-1 justify-center">
    <button
      type="button"
      onclick={onOpenSearch}
      aria-keyshortcuts="Control+K Meta+K"
      title={shortcutTitle('jump', 'Jump to table, column, index')}
      class="flex h-[30px] w-full max-w-[440px] items-center gap-2 rounded-control border border-border bg-bg px-2.5 text-muted transition-colors hover:border-accent hover:text-text"
    >
      <Icon name="search" size={14} />
      <span class="flex-1 truncate text-left text-[13px]">
        Jump to table, column, index...
      </span>
      <span
        class="font-mono shrink-0 rounded-[4px] border border-border px-1.5 py-px text-[11px] text-muted"
      >
        Ctrl K
      </span>
    </button>
  </div>

  <div class="flex shrink-0 items-center gap-2">
    <ThemeToggle />
  </div>
</header>
