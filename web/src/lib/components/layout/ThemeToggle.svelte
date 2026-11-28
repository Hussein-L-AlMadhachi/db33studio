<script lang="ts">
  import IconButton from '../ui/IconButton.svelte';
  import { shortcutTitle } from '../../shortcuts';
  import { theme } from '../../stores/theme.svelte';
</script>

<IconButton
  ariaLabel="Toggle dark / light mode"
  icon={theme.isDark ? 'sun' : 'moon'}
  variant="default"
  class="h-[34px] w-[34px]"
  title={shortcutTitle('toggleTheme', `Switch to ${theme.isDark ? 'light' : 'dark'} mode`)}
  onclick={() => theme.toggle()}
/>
