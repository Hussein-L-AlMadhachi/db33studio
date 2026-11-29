<script lang="ts">
  import { untrack } from 'svelte';
  import { analyze } from '../../complete/analyze';
  import { columnSources, suggest, type CompletionData } from '../../complete/suggest';
  import { runTarget } from '../../editor';
  import { dialectLabel, highlight, type Dialect } from '../../highlight';
  import { countLines, lineGutterWidth, lineNumbersText } from '../../lines';
  import type { SqlDialect } from '../../sql/vocabulary';
  import { catalog } from '../../stores/catalog.svelte';
  import { columns } from '../../stores/columns.svelte';
  import CompletionList from './CompletionList.svelte';

  interface Props {
    value: string;
    dialect: Dialect;
    /** Connection the statement will run on; drives table and column names. */
    connectionId: number | null;
    class?: string;
    onchange: (value: string) => void;
    onrun: (value: string) => void;
  }

  let {
    value,
    dialect,
    connectionId,
    class: className = '',
    onchange,
    onrun,
  }: Props = $props();

  const POPUP_WIDTH = 340;
  const POPUP_MAX_HEIGHT = 248;
  /** Below this many pixels under the caret the list prefers to flip above it. */
  const POPUP_MIN_HEIGHT = 96;
  /** Distance between the caret line and the popup, and from the editor frame. */
  const POPUP_GAP = 4;
  /** Rows skipped by PageUp / PageDown. */
  const POPUP_PAGE = 8;

  const completionId = `sql-completion-${Math.random().toString(36).slice(2, 9)}`;

  /** Local buffer so typing never waits for a store round trip. */
  let text = $state(untrack(() => value));
  let element = $state<HTMLTextAreaElement | null>(null);
  let highlightLayer = $state<HTMLPreElement | null>(null);
  /** Hidden twin used to measure how far the caret is into its line. */
  let measureLayer = $state<HTMLSpanElement | null>(null);

  let caret = $state(untrack(() => value.length));
  let scrollTop = $state(0);
  let scrollLeft = $state(0);

  /** True while the popup is armed; empty suggestions simply render nothing. */
  let suggesting = $state(false);
  let selected = $state(0);
  let popup = $state<{
    left: number;
    top: number;
    width: number;
    maxHeight: number;
  } | null>(null);

  /** The highlighted copy of `text` rendered under the transparent textarea. */
  const highlighted = $derived(highlight(text, dialect));

  /** Decorative gutter: width follows the line count, numbers follow the scroll. */
  const lineCount = $derived(countLines(text));
  const gutterWidth = $derived(lineGutterWidth(lineCount));
  const gutterNumbers = $derived(lineNumbersText(lineCount));

  // Redis has no SQL dialect, but this editor is only mounted for SQL engines.
  const sqlDialect = $derived<SqlDialect>(dialect === 'redis' ? 'sqlite' : dialect);

  const analysis = $derived(analyze(text, caret));

  const completionData = $derived.by((): CompletionData => {
    const id = connectionId;
    const tree = catalog.connectionId === id ? catalog.tree : null;
    const schemas = (tree?.schemas ?? []).map((schema) => schema.name);

    return {
      schemas,
      primarySchema: pickPrimarySchema(schemas, tree?.database ?? null, sqlDialect),
      tables: (tree?.schemas ?? []).flatMap((schema) =>
        schema.tables.map((table) => ({
          schema: schema.name,
          name: table.name,
          kind: table.kind,
        })),
      ),
      columns: (schema, table) => (id === null ? null : columns.get(id, schema, table)),
      names: (schema, table) => (id === null ? null : columns.names(id, schema, table)),
      schemaLabel: sqlDialect === 'mysql' ? 'database' : 'schema',
    };
  });

  const items = $derived(suggesting ? suggest(analysis, completionData, sqlDialect) : []);
  const activeIndex = $derived(Math.min(selected, Math.max(items.length - 1, 0)));

  // Remembers the prop we last synced from, so our own writes are not
  // mistaken for an external reset (Clear, tab restore).
  let seenValue = untrack(() => value);

  $effect(() => {
    const incoming = value;
    if (incoming === seenValue) return;
    seenValue = incoming;

    untrack(() => {
      if (text === incoming) return;
      text = incoming;
      caret = Math.min(caret, incoming.length);
      suggesting = false;
    });
  });

  /** Keep the gutter and highlight layer aligned while the textarea scrolls. */
  function syncScroll(): void {
    if (element === null) return;
    scrollTop = element.scrollTop;
    scrollLeft = element.scrollLeft;
    if (highlightLayer === null) return;
    highlightLayer.scrollTop = element.scrollTop;
    highlightLayer.scrollLeft = element.scrollLeft;
  }

  function commit(next: string): void {
    text = next;
    onchange(next);
    // The caret can move the scroll position before the highlight re-renders.
    requestAnimationFrame(syncScroll);
  }

  function insertIndent(): void {
    const node = element;
    if (node === null) return;

    const start = node.selectionStart;
    const end = node.selectionEnd;
    const next = `${node.value.slice(0, start)}  ${node.value.slice(end)}`;

    // Write through the DOM first so the caret stays exactly where it was.
    node.value = next;
    node.selectionStart = start + 2;
    node.selectionEnd = start + 2;
    caret = start + 2;
    commit(next);
  }

  /** Which schema unqualified names resolve to, without a prefix. */
  function pickPrimarySchema(
    schemas: string[],
    database: string | null,
    sql: SqlDialect,
  ): string | null {
    if (schemas.length === 0) return null;

    // MySQL calls its schemas databases, and the connected one is the default.
    if (sql === 'mysql' && database !== null) {
      const connected = schemas.find(
        (schema) => schema.toLowerCase() === database.toLowerCase(),
      );
      if (connected !== undefined) return connected;
    }

    return schemas.find((schema) => schema.toLowerCase() === 'public') ?? schemas[0] ?? null;
  }

  function closePopup(): void {
    suggesting = false;
    popup = null;
  }

  function moveSelection(delta: number): void {
    const count = items.length;
    if (count === 0) return;
    selected = (((activeIndex + delta) % count) + count) % count;
  }

  /** Replaces the typed word (or dotted segment) with a suggestion. */
  function apply(index: number): void {
    const node = element;
    const item = items[index];
    if (node === null || item === undefined) return;

    const start = analysis.replaceStart;
    const end = analysis.replaceEnd;
    const rest = node.value.slice(end);
    let insert = item.insert;
    let caretOffset = item.caret ?? insert.length;

    // The trailing space is only there to separate words; never double it.
    if (insert.endsWith(' ') && /^\s/.test(rest)) {
      insert = insert.slice(0, -1);
      caretOffset = Math.min(caretOffset, insert.length);
    }
    // A call that already has its parenthesis must not get a second one.
    if (insert.endsWith('()') && rest.startsWith('(')) {
      insert = insert.slice(0, -2);
      caretOffset = insert.length;
    }

    const next = `${node.value.slice(0, start)}${insert}${rest}`;
    const caretAfter = start + caretOffset;

    node.value = next;
    node.selectionStart = caretAfter;
    node.selectionEnd = caretAfter;

    caret = caretAfter;
    selected = 0;
    // Accepting a schema leaves the caret after a dot, and a function call
    // leaves it between the parentheses: keep the list going in both cases.
    suggesting = insert.endsWith('.') || caretOffset < insert.length;
    commit(next);
  }

  function handleKeydown(event: KeyboardEvent): void {
    const modified = event.metaKey || event.ctrlKey;

    if (event.key === 'Enter' && modified) {
      event.preventDefault();
      const node = element;
      onrun(
        node === null
          ? text
          : runTarget(node.value, node.selectionStart, node.selectionEnd),
      );
      return;
    }

    if (event.key === ' ' && modified) {
      event.preventDefault();
      selected = 0;
      suggesting = true;
      return;
    }

    if (
      suggesting &&
      (event.key === 'ArrowLeft' ||
        event.key === 'ArrowRight' ||
        event.key === 'Home' ||
        event.key === 'End')
    ) {
      closePopup();
    }

    if (suggesting && items.length > 0) {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        moveSelection(1);
        return;
      }
      if (event.key === 'ArrowUp') {
        event.preventDefault();
        moveSelection(-1);
        return;
      }
      if (event.key === 'PageDown') {
        event.preventDefault();
        moveSelection(POPUP_PAGE);
        return;
      }
      if (event.key === 'PageUp') {
        event.preventDefault();
        moveSelection(-POPUP_PAGE);
        return;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        closePopup();
        return;
      }
      if (event.key === 'Tab' && !event.shiftKey && !modified && !event.altKey) {
        // Tabbing a fresh line must still indent, and there the list only holds
        // keywords: a name or a symbol can be accepted, a bare word has to be
        // typed. Keyword rows are the ones that come with their trailing space.
        const item = items[activeIndex];
        const word = item === undefined || (item.kind === 'keyword' && item.insert.endsWith(' '));
        if (analysis.prefix !== '' || !word) {
          event.preventDefault();
          apply(activeIndex);
          return;
        }
      }
      // Enter completes before it breaks the line, even when nothing was
      // typed yet and the list is only ranked on position.
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        apply(activeIndex);
        return;
      }
    }

    if (event.key === 'Escape') {
      event.preventDefault();
      element?.blur();
      return;
    }

    const plainTab =
      event.key === 'Tab' &&
      !event.shiftKey &&
      !event.metaKey &&
      !event.ctrlKey &&
      !event.altKey;

    if (plainTab) {
      event.preventDefault();
      insertIndent();
    }
  }

  function handleInput(event: Event): void {
    const node = event.currentTarget;
    if (!(node instanceof HTMLTextAreaElement)) return;

    caret = node.selectionStart;
    selected = 0;

    // Opening on every keystroke would pop the list up after `)` or `;` too.
    // A newline is a line break, not a request for suggestions: arming the
    // list there would make the next Enter complete instead of indenting.
    const typed = node.value[node.selectionStart - 1] ?? '';
    suggesting = typed !== '\n' && typed !== '\r' && /[\w$.\s]/.test(typed);
    commit(node.value);
  }

  /** Movement the popup did not swallow: the list no longer matches the caret. */
  function handleKeyup(): void {
    if (suggesting || element === null) return;
    caret = element.selectionStart;
  }

  function handleClick(): void {
    closePopup();
    if (element !== null) caret = element.selectionStart;
  }

  /** Columns of the tables the statement mentions are fetched on demand. */
  $effect(() => {
    if (!suggesting) return;

    const id = connectionId;
    if (id === null) return;

    for (const table of columnSources(analysis, completionData)) {
      void columns.load(id, table.schema, table.name);
    }
  });

  /**
   * Anchors the popup under the caret. The textarea does not wrap and uses a
   * monospace font, so measuring the line up to the caret is enough to place
   * the list exactly where the next character will appear.
   */
  $effect(() => {
    // Tracked on purpose: the caret moves with the text and the scrollbars.
    void text;
    void caret;
    void scrollTop;
    void scrollLeft;
    const count = items.length;

    const node = element;
    const measure = measureLayer;
    if (!suggesting || count === 0 || node === null || measure === null) {
      popup = null;
      return;
    }

    const before = text.slice(0, caret);
    const lineStart = before.lastIndexOf('\n') + 1;
    const line = countLines(before) - 1;
    measure.textContent = before.slice(lineStart);

    const style = getComputedStyle(node);
    const lineHeight = Number.parseFloat(style.lineHeight) || 20;
    const paddingTop = Number.parseFloat(style.paddingTop) || 8;
    const paddingLeft = Number.parseFloat(style.paddingLeft) || 44;

    const frame = node.parentElement;
    const frameWidth = frame?.clientWidth ?? node.clientWidth;
    const frameHeight = frame?.clientHeight ?? node.clientHeight;

    const caretX = paddingLeft + measure.getBoundingClientRect().width - node.scrollLeft;
    const caretY = paddingTop + (line + 1) * lineHeight - node.scrollTop;

    const width = Math.max(200, Math.min(POPUP_WIDTH, frameWidth - POPUP_GAP * 2));
    const left = Math.min(
      Math.max(POPUP_GAP, caretX),
      Math.max(POPUP_GAP, frameWidth - width - POPUP_GAP),
    );

    // Flip above the caret when the editor is too short to show the list below.
    // The height follows the room that is actually left, so the panel is never
    // clipped by the editor frame.
    const below = frameHeight - caretY - POPUP_GAP;
    const above = caretY - lineHeight - POPUP_GAP;
    const flip = below < POPUP_MIN_HEIGHT && above > below;
    const room = Math.max(flip ? above : below, POPUP_MIN_HEIGHT / 2) - 2;
    const maxHeight = Math.min(POPUP_MAX_HEIGHT, room);
    const top = flip
      ? Math.max(POPUP_GAP, caretY - lineHeight - POPUP_GAP - maxHeight)
      : caretY + POPUP_GAP;

    popup = { left, top, width, maxHeight };
  });

  $effect(() => {
    if (element !== null && highlightLayer !== null) {
      untrack(syncScroll);
    }
  });
</script>

<div class="flex h-full min-h-0 flex-col {className}">
  <div
    class="relative min-h-0 flex-1 overflow-hidden rounded-card border border-border bg-bg transition-colors focus-within:border-accent"
    style="--gutter-width: {gutterWidth}px"
  >
    <pre
      bind:this={highlightLayer}
      class="editor-layer pointer-events-none absolute inset-0 overflow-hidden text-text"
      aria-hidden="true">{@html highlighted}{'\n'}</pre>

    <textarea
      bind:this={element}
      aria-label="SQL query"
      aria-autocomplete="list"
      aria-controls={completionId}
      aria-activedescendant={suggesting && items.length > 0
        ? `${completionId}-${activeIndex}`
        : undefined}
      class="editor-layer absolute inset-0 h-full w-full resize-none overflow-auto border-0 bg-transparent text-transparent caret-text outline-none placeholder:text-faint focus-visible:outline-none"
      value={text}
      placeholder="SELECT * FROM ..."
      spellcheck="false"
      autocapitalize="off"
      autocomplete="off"
      autocorrect="off"
      wrap="off"
      oninput={handleInput}
      onkeydown={handleKeydown}
      onkeyup={handleKeyup}
      onclick={handleClick}
      onblur={closePopup}
      onscroll={syncScroll}
    ></textarea>

    <div class="editor-gutter" aria-hidden="true">
      <div
        class="editor-gutter-inner line-numbers"
        style="transform: translateY(-{scrollTop}px)"
      >{gutterNumbers}</div>
    </div>

    <span bind:this={measureLayer} class="caret-measure" aria-hidden="true"></span>

    {#if popup !== null}
      <CompletionList
        id={completionId}
        {items}
        selected={activeIndex}
        left={popup.left}
        top={popup.top}
        width={popup.width}
        maxHeight={popup.maxHeight}
        prefix={analysis.prefix}
        onaccept={apply}
        onhover={(index) => (selected = index)}
      />
    {/if}
  </div>

  <div class="mt-1.5 flex shrink-0 flex-wrap items-center gap-x-2 gap-y-1 text-[11px] leading-relaxed text-muted">
    <span class="min-w-0">
      Statements are executed in order; select text to run only that part. Destructive
      statements are your responsibility.
    </span>
    <span class="flex-1"></span>
    <span
      class="mono shrink-0 text-faint"
      title="Suggestions open as you type. Enter or Tab accepts the highlighted one; Shift+Enter breaks the line."
    >
      Tab &middot; complete
    </span>
    <span
      class="mono shrink-0 rounded border border-border px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-faint"
      title="Syntax highlighting dialect"
    >
      {dialectLabel(dialect)}
    </span>
  </div>
</div>

<style>
  /*
   * The textarea and the highlight layer must use identical metrics or the
   * caret drifts from the visible glyphs. No wrapping keeps the two layers
   * aligned even when a scrollbar appears.
   */
  .editor-layer {
    margin: 0;
    /* Both the textarea and the pre clear the decorative gutter by the same
     * amount, so the caret and the highlighted glyphs stay aligned. The extra
     * 10px keeps the first glyph off the gutter divider. */
    padding: 8px 14px 12px calc(var(--gutter-width, 34px) + 10px);
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
    font-size: 12.5px;
    line-height: 1.6;
    letter-spacing: normal;
    tab-size: 2;
    white-space: pre;
    overflow-wrap: normal;
    word-break: normal;
  }

  textarea.editor-layer::selection {
    background: color-mix(in srgb, var(--accent) 30%, transparent);
  }

  /*
   * Invisible twin of the editor layer with identical metrics. Writing the text
   * before the caret into it gives the popup an exact caret offset without
   * guessing a character width.
   */
  .caret-measure {
    position: absolute;
    top: 0;
    left: 0;
    visibility: hidden;
    pointer-events: none;
    white-space: pre;
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
    font-size: 12.5px;
    line-height: 1.6;
    letter-spacing: normal;
    tab-size: 2;
  }

  /*
   * Opaque so code scrolling sideways underneath never shows through the
   * numbers. pointer-events: none lets a drag that starts here hit the
   * textarea, which is how gutter-to-text selections keep working.
   */
  .editor-gutter {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    width: var(--gutter-width, 34px);
    overflow: hidden;
    background: var(--bg);
    border-right: 1px solid var(--border);
    /* Clicks pass through to the textarea underneath. */
    user-select: none;
    -webkit-user-select: none;
    pointer-events: none;
  }

  /* Same font metrics as .editor-layer, without its horizontal padding. */
  .editor-gutter-inner {
    padding: 8px 10px 0 0;
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
    font-size: 12.5px;
    line-height: 1.6;
    letter-spacing: normal;
    white-space: pre;
    will-change: transform;
  }
</style>
