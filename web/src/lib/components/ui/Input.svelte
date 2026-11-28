<script lang="ts">
  interface Props {
    value?: string;
    type?: 'text' | 'password' | 'number';
    id?: string;
    ariaLabel?: string;
    placeholder?: string;
    invalid?: boolean;
    disabled?: boolean;
    mono?: boolean;
    size?: 'md' | 'lg';
    class?: string;
    onEnter?: () => void;
    /** Called after every edit, so a parent can mirror the value in its own state. */
    onInput?: (value: string) => void;
    onBlur?: () => void;
    /** Extra key handling, e.g. arrow navigation in a search palette. */
    onKeydown?: (event: KeyboardEvent) => void;
  }

  let {
    value = $bindable(''),
    type = 'text',
    id,
    ariaLabel,
    placeholder,
    invalid = false,
    disabled = false,
    mono = false,
    size = 'md',
    class: className = '',
    onEnter,
    onInput,
    onBlur,
    onKeydown,
  }: Props = $props();

  let classes = $derived(
    [
      'w-full rounded-control border bg-bg text-text',
      size === 'lg' ? 'h-[36px] px-3' : 'h-[30px] px-2.5',
      'placeholder:text-faint disabled:cursor-not-allowed disabled:opacity-60',
      'transition-colors focus:border-accent focus:outline-none',
      invalid ? 'border-bad' : 'border-border',
      mono ? 'mono' : '',
      className,
    ].join(' '),
  );
</script>

<input
  {id}
  {type}
  {placeholder}
  {disabled}
  aria-label={ariaLabel}
  aria-invalid={invalid || undefined}
  value={value}
  class={classes}
  oninput={(event) => {
    value = event.currentTarget.value;
    onInput?.(value);
  }}
  onblur={() => onBlur?.()}
  onkeydown={(event) => {
    onKeydown?.(event);
    if (event.defaultPrevented) return;
    if (event.key === 'Enter' && onEnter) {
      event.preventDefault();
      onEnter();
    }
  }}
/>
