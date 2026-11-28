<script lang="ts">
  import { untrack } from 'svelte';
  import { errorMessage } from '../../api/client';
  import { runRedisCommand } from '../../api/redis';
  import type { RedisCommandResponse, RedisResultType, RedisType } from '../../api/types';
  import { formatDuration } from '../../format';
  import { highlight } from '../../highlight';
  import { FAST, fadeOut, flyIn } from '../../motion';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import Button from '../ui/Button.svelte';

  interface Props {
    connectionId: number;
    key: string | null;
    keyType: RedisType | null;
  }

  let { connectionId, key, keyType }: Props = $props();

  interface ResultLine {
    depth: number;
    index: number | null;
    text: string;
  }

  let command = $state('');
  let running = $state(false);
  let result = $state<RedisCommandResponse | null>(null);
  let error = $state<string | null>(null);

  let lastKey: string | null = null;
  let inputElement: HTMLTextAreaElement | null = $state(null);
  let highlightLayer: HTMLPreElement | null = $state(null);

  const placeholder = $derived(suggestCommand(key, keyType));
  const highlighted = $derived(highlight(command, 'redis'));
  const lines = $derived(
    result !== null && result.result_type === 'array' ? resultLines(result.value) : [],
  );

  /** The command is a single line; keep the highlight layer in step on scroll. */
  function syncScroll(): void {
    if (inputElement === null || highlightLayer === null) return;
    highlightLayer.scrollLeft = inputElement.scrollLeft;
  }

  // A command result belongs to the key it was run for.
  $effect(() => {
    const currentKey = key;
    untrack(() => {
      if (currentKey === lastKey) return;
      lastKey = currentKey;
      result = null;
      error = null;
    });
  });

  function suggestCommand(target: string | null, type: RedisType | null): string {
    if (target === null || target === '') return 'HGETALL user:1';
    switch (type) {
      case 'hash':
        return `HGETALL ${target}`;
      case 'string':
        return `GET ${target}`;
      case 'list':
        return `LRANGE ${target} 0 99`;
      case 'set':
        return `SMEMBERS ${target}`;
      case 'zset':
        return `ZRANGE ${target} 0 -1 REV WITHSCORES`;
      case 'stream':
        return `XREVRANGE ${target} + - COUNT 50`;
      default:
        return `TYPE ${target}`;
    }
  }

  function inline(value: unknown): string {
    if (value === null || value === undefined) return '(nil)';
    if (typeof value === 'string') return value;
    if (
      typeof value === 'number' ||
      typeof value === 'boolean' ||
      typeof value === 'bigint'
    ) {
      return String(value);
    }
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }

  function resultLines(value: unknown, depth = 0): ResultLine[] {
    if (!Array.isArray(value)) return [{ depth, index: null, text: inline(value) }];
    if (value.length === 0) return [{ depth, index: null, text: '(empty list)' }];

    const rendered: ResultLine[] = [];
    value.forEach((item, position) => {
      if (Array.isArray(item)) {
        rendered.push({ depth, index: position + 1, text: '' });
        rendered.push(...resultLines(item, depth + 1));
        return;
      }
      rendered.push({ depth, index: null, text: inline(item) });
    });
    return rendered;
  }

  function resultLabel(type: RedisResultType): string {
    return type === 'nil' ? 'nil' : type;
  }

  // Enter already runs from inside the box; this is the same action from the rest of the panel.
  $effect(() =>
    registerShortcut('submit', () => void run(), {
      active: () => !running && command.trim() !== '',
    }),
  );

  async function run(): Promise<void> {
    const text = command.trim();
    if (text === '' || running) return;

    running = true;
    error = null;
    try {
      result = await runRedisCommand(connectionId, text);
    } catch (caught) {
      result = null;
      error = errorMessage(caught);
    } finally {
      running = false;
    }
  }
</script>

<div class="shrink-0 border-t border-border bg-surface">
  {#if error !== null}
    <div
      class="border-b border-border bg-bg px-4 py-2.5"
      role="alert"
      in:flyIn={{ y: 4, duration: FAST }}
      out:fadeOut
    >
      <p class="mono whitespace-pre-wrap break-words text-[12px] text-bad">{error}</p>
    </div>
  {:else if result !== null}
    <div
      class="max-h-[240px] overflow-auto border-b border-border bg-bg px-4 py-2.5"
      in:flyIn={{ y: 4, duration: FAST }}
      out:fadeOut
    >
      <div class="mb-1.5 flex items-center gap-2">
        <span class="mono text-[10.5px] uppercase tracking-wide text-faint">
          {resultLabel(result.result_type)}
        </span>
        <span class="mono text-[10.5px] text-faint">
          {formatDuration(result.duration_ms)}
        </span>
      </div>

      {#if result.result_type === 'array'}
        <div class="mono text-[12.5px] leading-relaxed text-text">
          {#each lines as line, index (index)}
            <div
              class="flex gap-2 whitespace-pre-wrap break-words"
              style="padding-left: {line.depth * 16}px"
            >
              {#if line.index !== null}
                <span class="shrink-0 text-faint">{line.index})</span>
              {/if}
              {#if line.text !== ''}
                <span class="min-w-0">{line.text}</span>
              {/if}
            </div>
          {/each}
        </div>
      {:else if result.result_type === 'nil'}
        <p class="mono text-[12.5px] text-faint">(nil)</p>
      {:else if result.result_type === 'status'}
        <p class="mono whitespace-pre-wrap break-words text-[12.5px] text-ok">
          {inline(result.value)}
        </p>
      {:else}
        <p class="mono whitespace-pre-wrap break-words text-[12.5px] text-text">
          {inline(result.value)}
        </p>
      {/if}
    </div>
  {/if}

  <div class="flex items-center gap-2 px-4 py-2.5">
    <span class="mono shrink-0 text-[12px] text-accent">&gt;</span>
    <div
      class="relative h-[30px] min-w-0 flex-1 overflow-hidden rounded-control border border-border bg-bg focus-within:border-accent"
    >
      <pre
        bind:this={highlightLayer}
        class="command-layer pointer-events-none absolute inset-0 overflow-hidden text-text"
        aria-hidden="true">{@html highlighted}{' '}</pre>

      <textarea
        bind:this={inputElement}
        class="command-layer no-scrollbar absolute inset-0 h-full w-full resize-none overflow-x-auto overflow-y-hidden border-0 bg-transparent text-transparent caret-text outline-none placeholder:text-faint focus-visible:outline-none disabled:opacity-60"
        rows="1"
        aria-label="Redis command"
        placeholder={placeholder}
        spellcheck="false"
        autocomplete="off"
        autocapitalize="off"
        autocorrect="off"
        wrap="off"
        disabled={running}
        bind:value={command}
        oninput={syncScroll}
        onscroll={syncScroll}
        onkeydown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            void run();
          } else if (event.key === 'Escape') {
            event.preventDefault();
            inputElement?.blur();
          }
        }}
      ></textarea>
    </div>
    <Button
      variant="primary"
      loading={running}
      disabled={command.trim() === ''}
      title={shortcutTitle('submit', 'Run command')}
      onclick={() => void run()}
    >
      Run
    </Button>
  </div>
</div>

<style>
  .command-layer {
    margin: 0;
    padding: 5px 10px;
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
    font-size: 12.5px;
    line-height: 20px;
    letter-spacing: normal;
    white-space: pre;
    tab-size: 2;
  }

  textarea.command-layer::selection {
    background: color-mix(in srgb, var(--accent) 30%, transparent);
  }
</style>
