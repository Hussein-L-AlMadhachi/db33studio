<script lang="ts">
  import Icon from './Icon.svelte';
  import type { IconName } from './icons';
  import type { ButtonSize, ButtonVariant } from './types';

  interface Props {
    /** Required: icon-only controls have no visible text label. */
    ariaLabel: string;
    icon: IconName;
    /** Set for toggle buttons; omit for plain actions. */
    pressed?: boolean;
    variant?: ButtonVariant;
    size?: ButtonSize;
    disabled?: boolean;
    title?: string;
    class?: string;
    onclick?: (event: MouseEvent) => void;
  }

  let {
    ariaLabel,
    icon,
    pressed,
    variant = 'ghost',
    size = 'md',
    disabled = false,
    title,
    class: className = '',
    onclick,
  }: Props = $props();

  const variants: Record<ButtonVariant, string> = {
    default: 'border-border bg-surface text-text hover:bg-raised',
    primary: 'border-accent bg-accent text-on-accent hover:opacity-90',
    ghost:
      'border-transparent bg-transparent text-muted hover:bg-raised hover:text-text',
    danger: 'border-transparent text-muted hover:bg-bad/15 hover:text-bad',
  };

  const sizes: Record<ButtonSize, string> = {
    sm: 'h-[24px] w-[24px]',
    md: 'h-[30px] w-[30px]',
    lg: 'h-[36px] w-[36px]',
  };

  let classes = $derived(
    [
      'inline-flex select-none items-center justify-center rounded-control border',
      'transition-colors disabled:cursor-not-allowed disabled:opacity-50',
      variants[variant],
      sizes[size],
      className,
    ].join(' '),
  );
</script>

<button
  type="button"
  aria-label={ariaLabel}
  aria-pressed={pressed}
  {title}
  class={classes}
  {disabled}
  {onclick}
>
  <Icon name={icon} size={size === 'sm' ? 13 : 15} />
</button>
