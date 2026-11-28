<script lang="ts">
  import type { Snippet } from 'svelte';
  import { FAST, fadeIn, fadeOut } from '../../motion';
  import Spinner from './Spinner.svelte';
  import type { ButtonSize, ButtonVariant } from './types';

  interface Props {
    variant?: ButtonVariant;
    size?: ButtonSize;
    loading?: boolean;
    disabled?: boolean;
    type?: 'button' | 'submit';
    title?: string;
    /** Optional accessible name when the visible label is not descriptive enough. */
    ariaLabel?: string;
    class?: string;
    onclick?: (event: MouseEvent) => void;
    children?: Snippet;
  }

  let {
    variant = 'default',
    size = 'md',
    loading = false,
    disabled = false,
    type = 'button',
    title,
    ariaLabel,
    class: className = '',
    onclick,
    children,
  }: Props = $props();

  const variants: Record<ButtonVariant, string> = {
    default: 'border-border bg-surface text-text hover:bg-raised',
    primary: 'border-accent bg-accent text-on-accent hover:opacity-90',
    ghost:
      'border-transparent bg-transparent text-muted hover:bg-raised hover:text-text',
    danger: 'border-bad/40 bg-surface text-bad hover:bg-raised',
  };

  const sizes: Record<ButtonSize, string> = {
    sm: 'h-[24px] px-2 text-[12px] gap-1',
    md: 'h-[30px] px-2.5 gap-1.5',
    lg: 'h-[36px] px-3.5 gap-1.5 text-[13px]',
  };

  let classes = $derived(
    [
      'inline-flex select-none items-center justify-center rounded-control border font-medium',
      'transition-colors disabled:cursor-not-allowed disabled:opacity-50',
      variants[variant],
      sizes[size],
      className,
    ].join(' '),
  );
</script>

<button
  {type}
  {title}
  aria-label={ariaLabel}
  class={classes}
  disabled={disabled || loading}
  {onclick}
>
  {#if loading}
    <span class="inline-flex shrink-0" in:fadeIn={FAST} out:fadeOut>
      <Spinner size={size === 'sm' ? 11 : 13} />
    </span>
  {/if}
  {@render children?.()}
</button>
