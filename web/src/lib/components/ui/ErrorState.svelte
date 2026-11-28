<script lang="ts">
  import Button from './Button.svelte';
  import Icon from './Icon.svelte';

  interface Props {
    title: string;
    /** Raw driver or API message. Wrapped and scrollable so nothing is cut off. */
    message: string;
    /** Machine code such as ConnectionFailed. */
    code?: string | null;
    retryLabel?: string;
    onRetry: () => void;
    class?: string;
  }

  let {
    title,
    message,
    code = null,
    retryLabel = 'Try again',
    onRetry,
    class: className = '',
  }: Props = $props();
</script>

<div
  role="alert"
  class="flex w-full max-w-[460px] flex-col items-center gap-1.5 rounded-section border border-bad/40 bg-surface px-5 py-5 text-center {className}"
>
  <span
    class="mb-1 flex h-9 w-9 items-center justify-center rounded-card border border-bad/40 bg-bad/10 text-bad"
  >
    <Icon name="alert" size={18} />
  </span>
  <p class="text-[13px] font-semibold text-bad">{title}</p>
  <p
    class="max-h-[132px] w-full overflow-auto whitespace-pre-wrap break-words px-1 font-mono text-[12px] leading-relaxed text-text"
  >
    {message}
  </p>
  {#if code}
    <p class="font-mono text-[11px] text-muted">{code}</p>
  {/if}
  <Button size="sm" variant="danger" class="mt-1.5" onclick={onRetry}>
    {retryLabel}
  </Button>
</div>
