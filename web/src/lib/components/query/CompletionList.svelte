<script lang="ts">
  /**
   * The completion popup that floats over the SQL editor.
   *
   * Presentation only: the editor owns the caret, the keyboard and the accepted
   * value. Rows are focusable by mouse, but focus stays in the textarea, which
   * is why the wrapper cancels mousedown.
   */
  import type { Suggestion, SuggestionKind } from '../../complete/suggest';
  import { FAST, popIn } from '../../motion';

  interface Props {
    /** Element id of the listbox, referenced by the textarea's aria-controls. */
    id: string;
    items: Suggestion[];
    selected: number;
    left: number;
    top: number;
    width: number;
    maxHeight: number;
    /** Text already typed, highlighted inside each row. */
    prefix: string;
    onaccept: (index: number) => void;
    onhover: (index: number) => void;
  }

  let {
    id,
    items,
    selected,
    left,
    top,
    width,
    maxHeight,
    prefix,
    onaccept,
    onhover,
  }: Props = $props();

  const KIND_LABELS: Record<SuggestionKind, string> = {
    keyword: 'kw',
    function: 'fn',
    type: 'ty',
    table: 'tb',
    view: 'vw',
    column: 'col',
    schema: 'db',
    alias: 'al',
    index: 'idx',
    constraint: 'con',
    foreignkey: 'fk',
  };

  let list = $state<HTMLUListElement | null>(null);

  // Arrowing past the visible rows must scroll the list, not the page.
  $effect(() => {
    const row = list?.children[selected];
    if (row instanceof HTMLElement) row.scrollIntoView({ block: 'nearest' });
  });

  /** Splits a label so the typed prefix can be emphasised. */
  function split(label: string): { before: string; match: string; after: string } {
    const needle = prefix.toLowerCase();
    if (needle === '') return { before: label, match: '', after: '' };

    const index = label.toLowerCase().indexOf(needle);
    if (index < 0) return { before: label, match: '', after: '' };

    return {
      before: label.slice(0, index),
      match: label.slice(index, index + prefix.length),
      after: label.slice(index + prefix.length),
    };
  }
</script>

<div
  class="absolute z-20 overflow-hidden rounded-card border border-border bg-surface shadow-lg"
  style="left: {left}px; top: {top}px; width: {width}px"
  role="presentation"
  in:popIn={{ start: 0.98, duration: FAST }}
>
  <ul
    bind:this={list}
    {id}
    class="overflow-y-auto py-1"
    style="max-height: {maxHeight}px"
    role="listbox"
    aria-label="Completions"
  >
    {#each items as item, index (item.kind + ':' + item.label)}
      {@const text = split(item.label)}
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <!-- The textarea keeps focus and forwards the keys, so a row click only
           needs to apply the suggestion. Winning the mousedown would steal the
           focus and close the list before the click lands. -->
      <li
        id="{id}-{index}"
        role="option"
        aria-selected={index === selected}
        class="flex cursor-pointer items-center gap-2 px-2 py-[3px] {index === selected
          ? 'bg-accent-bg'
          : ''}"
        onmousedown={(event) => event.preventDefault()}
        onmouseenter={() => onhover(index)}
        onclick={() => onaccept(index)}
      >
        <span
          class="mono w-[22px] shrink-0 rounded border border-border text-center text-[9px] uppercase leading-[15px] {index ===
          selected
            ? 'text-accent'
            : 'text-faint'}">{KIND_LABELS[item.kind]}</span
        >
        <span
          class="mono min-w-0 flex-1 truncate text-[12px] {index === selected
            ? 'text-accent'
            : 'text-text'}"
        >
          {text.before}{#if text.match !== ''}<span class="font-semibold"
              >{text.match}</span
            >{/if}{text.after}
        </span>
        <span class="max-w-[45%] shrink-0 truncate text-[10px] text-faint">{item.detail}</span>
      </li>
    {/each}
  </ul>
</div>
