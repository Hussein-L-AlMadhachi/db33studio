<script lang="ts">
  import Button from '../ui/Button.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import Icon from '../ui/Icon.svelte';
  import { shortcutTitle } from '../../shortcuts';
  import { catalog } from '../../stores/catalog.svelte';
  import { connections } from '../../stores/connections.svelte';
  import { workspace } from '../../stores/workspace.svelte';

  function refreshTree(): void {
    const id = connections.activeId;
    if (id !== null) void catalog.load(id, true);
  }
</script>

<div class="flex h-full items-center justify-center">
  <EmptyState
    icon="database"
    title="No tabs open"
    description="Open a table from the tree or start a query."
  >
    {#snippet action()}
      <div class="flex items-center gap-2">
        <Button
          variant="primary"
          title={shortcutTitle('newQuery', 'New query')}
          onclick={() => workspace.openQuery()}
        >
          <Icon name="play" size={12} />
          New query
        </Button>
        <Button title={shortcutTitle('refresh', 'Refresh tree')} onclick={refreshTree}>
          <Icon name="refresh" size={13} />
          Refresh tree
        </Button>
      </div>
    {/snippet}
  </EmptyState>
</div>
