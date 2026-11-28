<script lang="ts">
  interface Props {
    size?: number;
    label?: string;
  }

  let { size = 14, label }: Props = $props();
</script>

<span
  class="inline-flex items-center justify-center"
  role={label ? 'status' : undefined}
  aria-live={label ? 'polite' : undefined}
>
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    class="animate-spin"
    aria-hidden="true"
  >
    <circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="2.5" opacity="0.25" />
    <path
      d="M21 12a9 9 0 0 0-9-9"
      stroke="currentColor"
      stroke-width="2.5"
      stroke-linecap="round"
    />
  </svg>
  {#if label}
    <span class="sr-only">{label}</span>
  {/if}
</span>
