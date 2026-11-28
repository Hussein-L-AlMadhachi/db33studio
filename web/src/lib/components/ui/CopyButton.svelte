<script lang="ts">
  import Button from './Button.svelte';
  import Icon from './Icon.svelte';
  import { registerShortcut, shortcutTitle, type ShortcutAction } from '../../shortcuts';
  import type { ButtonSize } from './types';

  interface Props {
    text: string;
    label?: string;
    size?: ButtonSize;
    disabled?: boolean;
    title?: string;
    class?: string;
    /** Registers a key chord for the same copy, and shows it in the title. */
    shortcut?: ShortcutAction;
  }

  let {
    text,
    label = 'Copy',
    size = 'sm',
    disabled = false,
    title,
    class: className = '',
    shortcut,
  }: Props = $props();

  let copied = $state(false);
  let timer: ReturnType<typeof setTimeout> | null = null;

  const hint = $derived(
    shortcut === undefined ? title : shortcutTitle(shortcut, title ?? label),
  );

  async function copy(): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
      if (timer !== null) clearTimeout(timer);
      timer = setTimeout(() => {
        copied = false;
        timer = null;
      }, 1500);
    } catch {
      copied = false;
    }
  }

  $effect(() => {
    return () => {
      if (timer !== null) clearTimeout(timer);
    };
  });

  $effect(() => {
    const action = shortcut;
    if (action === undefined) return;
    return registerShortcut(action, () => void copy(), { active: () => !disabled });
  });
</script>

<Button size={size} {disabled} title={hint} class={className} onclick={copy}>
  <Icon name={copied ? 'check' : 'copy'} size={size === 'sm' ? 12 : 14} />
  {copied ? 'Copied' : label}
</Button>
