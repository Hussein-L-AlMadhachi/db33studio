<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { fadeIn, fadeOut, reorder } from '../../motion';
  import { connections } from '../../stores/connections.svelte';
  import { connectionAddress, engineCode, engineLabel } from '../../format';
  import { shortcutTitle } from '../../shortcuts';

  interface Props {
    onNewConnection: () => void;
  }

  let { onNewConnection }: Props = $props();
</script>

<nav
  aria-label="Connections"
  class="flex w-[56px] shrink-0 flex-col items-center gap-2 overflow-y-auto border-r border-border bg-surface py-3"
>
  {#each connections.list as connection (connection.id)}
    {@const active = connection.id === connections.activeId}
    <button
      type="button"
      animate:reorder
      in:fadeIn
      out:fadeOut
      aria-label="{connection.name} ({engineLabel(connection.engine)})"
      title="{connection.name} · {connectionAddress(connection)}"
      aria-current={active ? 'true' : undefined}
      onclick={() => connections.setActive(connection.id)}
      class="font-mono flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-card border text-[12px] font-medium transition-colors {active
        ? 'border-accent bg-accent-bg text-accent'
        : 'border-border bg-transparent text-muted hover:border-faint hover:text-text'}"
    >
      {engineCode(connection.engine)}
    </button>
  {/each}

  <div class="my-1 h-px w-6 shrink-0 bg-border" aria-hidden="true"></div>

  <button
    type="button"
    aria-label="New connection"
    title={shortcutTitle('newConnection', 'New connection')}
    onclick={onNewConnection}
    class="flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-card border border-dashed border-border bg-transparent text-muted transition-colors hover:border-accent hover:text-accent"
  >
    <Icon name="plus" size={16} />
  </button>
</nav>
