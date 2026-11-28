<script lang="ts">
  import type { Connection } from '../../api/types';
  import { connectionAddress, engineCode, formatRelativeTime } from '../../format';
  import { shortcutTitle } from '../../shortcuts';
  import { fadeIn, fadeOut, reorder } from '../../motion';
  import Icon from '../ui/Icon.svelte';
  import IconButton from '../ui/IconButton.svelte';

  interface Props {
    connections: Connection[];
    selectedId: number | 'new';
    onSelect: (connection: Connection) => void;
    onNew: () => void;
    onDelete: (connection: Connection) => void;
  }

  let { connections, selectedId, onSelect, onNew, onDelete }: Props = $props();

  function lastUsed(connection: Connection): string {
    return connection.last_used_at ? formatRelativeTime(connection.last_used_at) : '';
  }
</script>

<aside
  class="flex w-full flex-col gap-4 border-b border-border bg-surface px-5 pb-5 pt-7 min-[900px]:max-w-[340px] min-[900px]:flex-[1_1_300px] min-[900px]:border-b-0 min-[900px]:border-r min-[900px]:pb-7"
>
  <div class="flex items-center gap-2 text-[15px] font-semibold text-text">
    <Icon name="database" size={20} class="text-accent" />
    DB33 Studio
  </div>

  <div class="mt-3 text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
    Saved connections
  </div>

  <div class="flex flex-col gap-1.5">
    {#each connections as connection (connection.id)}
      {@const selected = connection.id === selectedId}
      <div
        animate:reorder
        in:fadeIn
        out:fadeOut
        class="flex items-center rounded-card border transition-colors {selected
          ? 'border-accent bg-accent-bg'
          : 'border-border bg-bg hover:border-faint'}"
      >
        <button
          type="button"
          aria-current={selected ? 'true' : undefined}
          onclick={() => onSelect(connection)}
          class="flex min-w-0 flex-1 items-center gap-3 rounded-l-card py-2.5 pl-3 pr-1 text-left"
        >
          <span
            class="mono flex h-8 w-8 shrink-0 items-center justify-center rounded-card bg-raised text-[11.5px] font-medium {selected
              ? 'text-accent'
              : 'text-muted'}"
          >
            {engineCode(connection.engine)}
          </span>
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="truncate text-[13px] font-semibold text-text">{connection.name}</span>
            <span class="mono truncate text-[11.5px] leading-tight text-muted">
              {connectionAddress(connection)}
            </span>
          </span>
        </button>
        <div class="flex shrink-0 items-center gap-0.5 pr-1.5">
          <span class="whitespace-nowrap text-[11.5px] text-muted">{lastUsed(connection)}</span>
          <IconButton
            ariaLabel="Delete {connection.name}"
            title="Delete {connection.name}"
            icon="trash"
            variant="danger"
            size="sm"
            onclick={() => onDelete(connection)}
          />
        </div>
      </div>
    {:else}
      <p class="px-1 text-[12px] leading-relaxed text-muted">
        Nothing saved yet. Fill in the form to add your first connection.
      </p>
    {/each}
  </div>

  <button
    type="button"
    onclick={onNew}
    title={shortcutTitle('newConnection', 'New connection')}
    class="flex h-[38px] w-full items-center justify-center gap-1.5 rounded-card border border-dashed border-border bg-transparent text-[13px] font-medium text-muted transition-colors hover:border-accent hover:text-accent"
  >
    <Icon name="plus" size={14} />
    New connection
  </button>

  <div class="flex-1"></div>

  <p class="text-[12px] leading-relaxed text-muted">
    Runs on localhost. Connections are stored in a local config file - nothing leaves this
    machine.
  </p>
</aside>
