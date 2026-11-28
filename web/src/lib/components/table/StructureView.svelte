<script lang="ts">
  import { ApiError, errorMessage } from '../../api/client';
  import { fetchTableStructure } from '../../api/schema';
  import type {
    ConstraintKind,
    IndexInfo,
    StructureColumn,
    TableStructure,
  } from '../../api/types';
  import { formatBytes } from '../../format';
  import { highlight, type Dialect } from '../../highlight';
  import { countLines, lineGutterWidth, lineNumbersText } from '../../lines';
  import { fadeIn, fadeOut, reorder } from '../../motion';
  import { shortcutTitle } from '../../shortcuts';
  import Badge from '../ui/Badge.svelte';
  import Button from '../ui/Button.svelte';
  import CopyButton from '../ui/CopyButton.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import Spinner from '../ui/Spinner.svelte';
  import type { BadgeTone } from '../ui/types';
  import { readStructureCache, structureKey, writeStructureCache } from './tableState.svelte';

  interface Props {
    connectionId: number;
    schema: string | null;
    table: string;
    refreshToken: number;
    /** Engine of the connection, for the DDL highlighting vocabulary. */
    dialect: Dialect;
    /** DDL of the loaded structure, so the toolbar can export it. */
    ddl?: string | null;
    /** Reported to the toolbar for its refresh spinner. */
    loading?: boolean;
  }

  let {
    connectionId,
    schema,
    table,
    refreshToken,
    dialect,
    ddl = $bindable(null),
    loading = $bindable(false),
  }: Props = $props();

  const EMPTY = '\u2014';

  interface StructureSnapshot {
    /** Structure key the payload was fetched for. */
    key: string;
    structure: TableStructure;
  }

  interface StructureFailure {
    key: string;
    message: string;
    code: string;
  }

  const identity = $derived(structureKey(connectionId, schema, table));

  /**
   * The structure and the failure are stamped with the table they belong to.
   * A switched tab therefore renders as loading/error instead of flashing the
   * previous table's columns and DDL.
   */
  let loaded = $state<StructureSnapshot | null>(null);
  let failure = $state<StructureFailure | null>(null);
  let requestId = 0;

  const currentStructure = $derived.by(() => {
    if (loaded !== null && loaded.key === identity) return loaded.structure;
    return readStructureCache(identity)?.structure ?? null;
  });

  const currentError = $derived(
    failure !== null && failure.key === identity ? failure : null,
  );

  const columns = $derived(currentStructure?.columns ?? []);
  const constraints = $derived(currentStructure?.constraints ?? []);
  /** DDL is rendered as escaped, tokenised markup by the shared highlighter. */
  const highlightedDdl = $derived(
    currentStructure?.ddl == null ? '' : highlight(currentStructure.ddl, dialect),
  );
  const ddlLineCount = $derived(
    currentStructure?.ddl == null ? 0 : countLines(currentStructure.ddl),
  );
  const ddlGutterWidth = $derived(lineGutterWidth(ddlLineCount));
  const ddlNumbers = $derived(lineNumbersText(ddlLineCount));
  const indexes = $derived(currentStructure?.indexes ?? []);
  const outgoing = $derived(currentStructure?.foreign_keys.outgoing ?? []);
  const incoming = $derived(currentStructure?.foreign_keys.incoming ?? []);
  const indexBytes = $derived(
    indexes.reduce((total, index) => total + (index.size_bytes ?? 0), 0),
  );
  const hasIndexBytes = $derived(indexes.some((index) => index.size_bytes !== null));
  const indexTotal = $derived(
    hasIndexBytes ? `${indexes.length} · ${formatBytes(indexBytes)}` : String(indexes.length),
  );

  const constraintTones: Record<ConstraintKind, BadgeTone> = {
    'PRIMARY KEY': 'pk',
    'FOREIGN KEY': 'fk',
    UNIQUE: 'muted',
    CHECK: 'warn',
  };

  const fkTargets = $derived.by(() => {
    const targets = new Map<string, string>();
    for (const foreignKey of outgoing) {
      foreignKey.columns.forEach((column, position) => {
        const target =
          foreignKey.references_columns[position] ??
          foreignKey.references_columns[0] ??
          '';
        targets.set(
          column,
          target === ''
            ? foreignKey.references_table
            : `${foreignKey.references_table}.${target}`,
        );
      });
    }
    return targets;
  });

  $effect(() => {
    const key = identity;
    const token = refreshToken;
    const cached = readStructureCache(key);

    if (cached !== undefined && cached.token === token) {
      loaded = { key, structure: cached.structure };
      failure = null;
      loading = false;
      return;
    }
    void load(key, token, connectionId, schema, table);
  });

  $effect(() => {
    ddl = currentStructure?.ddl ?? null;
  });

  async function load(
    key: string,
    token: number,
    connectionIdValue: number,
    schemaValue: string | null,
    tableValue: string,
  ): Promise<void> {
    const request = ++requestId;
    const cached = readStructureCache(key);
    if (cached !== undefined) loaded = { key, structure: cached.structure };
    failure = null;
    loading = true;

    try {
      const result = await fetchTableStructure(
        connectionIdValue,
        schemaValue,
        tableValue,
      );
      if (request !== requestId) return;
      loaded = { key, structure: result };
      writeStructureCache(key, result, token);
    } catch (caught) {
      if (request !== requestId) return;
      const api = caught instanceof ApiError ? caught : null;
      failure = {
        key,
        message: errorMessage(caught),
        code: api?.code ?? 'Error',
      };
    } finally {
      if (request === requestId) loading = false;
    }
  }

  function retry(): void {
    void load(identity, refreshToken, connectionId, schema, table);
  }

  function keyTarget(column: StructureColumn): string | null {
    return fkTargets.get(column.name) ?? null;
  }

  function indexSize(index: IndexInfo): string {
    return index.size_bytes === null ? EMPTY : formatBytes(index.size_bytes);
  }
</script>

{#if currentStructure === null}
  {#if currentError !== null}
    <div class="flex h-full items-center justify-center overflow-auto p-5">
      <ErrorState
        title={currentError.code === 'ConnectionFailed'
          ? 'Database unavailable'
          : 'Cannot load the table structure'}
        message={currentError.message}
        code={currentError.code}
        onRetry={retry}
      />
    </div>
  {:else}
    <div
      class="flex h-full items-center justify-center text-muted"
      role="status"
      aria-label="Loading structure"
    >
      <Spinner size={18} />
    </div>
  {/if}
{:else}
  <div class="h-full overflow-auto">
    <div class="space-y-5 p-5">
      {#if currentError !== null}
        <div
          class="flex items-start gap-2 rounded-card border border-bad/40 bg-bad/10 px-3 py-2 text-bad"
          role="alert"
        >
          <Icon name="alert" size={14} class="mt-0.5" />
          <div class="min-w-0 flex-1">
            <p class="text-[12px] font-semibold">
              Could not refresh the structure. Showing the last loaded copy.
            </p>
            <p class="break-words font-mono text-[12px] leading-relaxed text-text">
              {currentError.message}
            </p>
          </div>
          <Button
            size="sm"
            variant="danger"
            title={shortcutTitle('refresh', 'Retry loading the structure')}
            onclick={retry}>Retry</Button
          >
        </div>
      {/if}

      <section
        class="overflow-hidden rounded-section border border-border bg-surface"
        in:fadeIn
        out:fadeOut
      >
        <div class="flex items-center gap-2.5 border-b border-border px-3.5 py-3">
          <h2 class="text-[14px] font-semibold">Columns</h2>
          <span class="text-[12px] text-muted">{columns.length}</span>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full border-collapse text-left">
            <thead>
              <tr>
                <th class="whitespace-nowrap border-b border-border px-3.5 py-2 text-[12px] font-medium text-muted">#</th>
                <th class="whitespace-nowrap border-b border-border px-3.5 py-2 text-[12px] font-medium text-muted">Name</th>
                <th class="whitespace-nowrap border-b border-border px-3.5 py-2 text-[12px] font-medium text-muted">Type</th>
                <th class="whitespace-nowrap border-b border-border px-3.5 py-2 text-[12px] font-medium text-muted">Nullable</th>
                <th class="whitespace-nowrap border-b border-border px-3.5 py-2 text-[12px] font-medium text-muted">Default</th>
                <th class="whitespace-nowrap border-b border-border px-3.5 py-2 text-[12px] font-medium text-muted">Keys</th>
                <th class="whitespace-nowrap border-b border-border px-3.5 py-2 text-[12px] font-medium text-muted">Comment</th>
              </tr>
            </thead>
            <tbody>
              {#each columns as column, index (column.name)}
                {@const target = keyTarget(column)}
                <tr class="hover:bg-raised/40" animate:reorder>
                  <td class="border-b border-border px-3.5 py-2 align-top font-mono text-[12px] text-muted">
                    {index + 1}
                  </td>
                  <td class="border-b border-border px-3.5 py-2 align-top font-mono font-medium">
                    {column.name}
                  </td>
                  <td class="border-b border-border px-3.5 py-2 align-top font-mono text-accent">
                    {column.data_type}
                  </td>
                  <td class="border-b border-border px-3.5 py-2 align-top {column.nullable
                    ? 'text-muted'
                    : 'text-text'}">
                    {column.nullable ? 'NULL' : 'NOT NULL'}
                  </td>
                  <td class="border-b border-border px-3.5 py-2 align-top font-mono text-[12px] text-muted">
                    {column.default ?? EMPTY}
                  </td>
                  <td class="border-b border-border px-3.5 py-2 align-top">
                    <div class="flex flex-wrap items-center gap-1">
                      {#if column.is_primary_key}
                        <Badge tone="pk" label="PK" />
                      {/if}
                      {#if column.is_foreign_key}
                        <Badge tone="fk" label="FK" />
                        {#if target !== null}
                          <span class="font-mono text-[11px] text-fk">{target}</span>
                        {/if}
                      {/if}
                      {#if column.is_indexed}
                        <Badge tone="muted" label="IDX" />
                      {/if}
                      {#if column.check !== null}
                        <Badge tone="warn" label="CHECK" />
                      {/if}
                    </div>
                  </td>
                  <td class="border-b border-border px-3.5 py-2 align-top text-[12.5px] text-muted">
                    {column.comment ?? ''}
                  </td>
                </tr>
              {:else}
                <tr>
                  <td colspan="7" class="px-3.5 py-3 text-[12px] text-muted">None</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </section>

      <div
        class="grid grid-cols-[repeat(auto-fit,minmax(380px,1fr))] gap-5"
        in:fadeIn
        out:fadeOut
      >
        <section class="overflow-hidden rounded-section border border-border bg-surface">
          <div class="flex items-center gap-2.5 border-b border-border px-3.5 py-3">
            <h2 class="text-[14px] font-semibold">Constraints</h2>
            <span class="text-[12px] text-muted">{constraints.length}</span>
          </div>
          {#each constraints as constraint (constraint.name)}
            <div
              class="flex flex-col gap-[5px] border-b border-border px-3.5 py-2.5"
              animate:reorder
            >
              <div class="flex flex-wrap items-center gap-2">
                <Badge tone={constraintTones[constraint.kind]} label={constraint.kind} />
                <span class="font-mono text-[12.5px] font-medium">{constraint.name}</span>
              </div>
              <div class="whitespace-pre-wrap break-words font-mono text-[12px] text-muted">
                {@html highlight(constraint.definition, dialect)}
              </div>
            </div>
          {:else}
            <div class="px-3.5 py-3 text-[12px] text-muted">None</div>
          {/each}
        </section>

        <section class="overflow-hidden rounded-section border border-border bg-surface">
          <div class="flex items-center gap-2.5 border-b border-border px-3.5 py-3">
            <h2 class="text-[14px] font-semibold">Indexes</h2>
            <span class="text-[12px] text-muted">{indexTotal}</span>
          </div>
          {#each indexes as index (index.name)}
            <div
              class="flex flex-col gap-[5px] border-b border-border px-3.5 py-2.5"
              animate:reorder
            >
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-[12.5px] font-medium">{index.name}</span>
                <Badge tone="muted" label={index.method} />
                {#if index.unique}
                  <Badge tone="pk" label="UNIQUE" />
                {/if}
                <span class="flex-1"></span>
                <span class="font-mono text-[11px] text-muted">{indexSize(index)}</span>
              </div>
              <div class="whitespace-pre-wrap break-words font-mono text-[12px] text-muted">
                {@html highlight(index.definition, dialect)}
              </div>
            </div>
          {:else}
            <div class="px-3.5 py-3 text-[12px] text-muted">None</div>
          {/each}
        </section>
      </div>

      <section
        class="overflow-hidden rounded-section border border-border bg-surface"
        in:fadeIn
        out:fadeOut
      >
        <div class="flex flex-wrap items-center gap-2.5 border-b border-border px-3.5 py-3">
          <h2 class="text-[14px] font-semibold">Foreign keys</h2>
          <span class="text-[12px] text-muted">
            {outgoing.length} outgoing · {incoming.length} incoming
          </span>
        </div>

        {#if outgoing.length === 0 && incoming.length === 0}
          <div class="px-3.5 py-3 text-[12px] text-muted" in:fadeIn out:fadeOut>None</div>
        {:else}
          <div class="flex flex-wrap items-center justify-center px-[18px] py-[18px]">
            <div class="flex flex-col gap-2.5">
              <div class="text-[11px] font-semibold uppercase tracking-[.06em] text-muted">
                Referenced by
              </div>
              {#each incoming as foreignKey (foreignKey.name)}
                <div
                  class="flex w-[230px] flex-col gap-[3px] rounded-card border border-border bg-bg px-3 py-[9px]"
                  animate:reorder
                >
                  <span class="font-mono text-[12.5px] font-medium">
                    {foreignKey.table}<span class="text-fk">.{foreignKey.columns.join(', ')}</span>
                  </span>
                  <span class="font-mono text-[11px] text-muted">
                    ON DELETE {foreignKey.on_delete}
                  </span>
                </div>
              {:else}
                <span class="text-[12px] text-muted">None</span>
              {/each}
            </div>

            <div aria-hidden="true" class="relative mx-3 mt-[22px] h-px w-14 bg-fk">
              <span class="absolute -right-0.5 -top-[8px] text-[12px] text-fk">&#9654;</span>
            </div>

            <div
              class="mt-[22px] w-[220px] overflow-hidden rounded-section border-[1.5px] border-accent bg-bg"
            >
              <div class="bg-accent-bg px-3 py-2 font-mono font-semibold">{table}</div>
              <div class="max-h-[220px] overflow-auto">
                {#each columns as column (column.name)}
                  <div
                    class="flex justify-between gap-2 border-t border-border px-3 py-1.5 font-mono text-[12px]"
                  >
                    <span class="truncate">{column.name}</span>
                    {#if column.is_primary_key}
                      <span class="text-pk">PK</span>
                    {:else if column.is_foreign_key}
                      <span class="text-fk">FK</span>
                    {/if}
                  </div>
                {:else}
                  <div class="border-t border-border px-3 py-1.5 text-[12px] text-muted">
                    None
                  </div>
                {/each}
              </div>
            </div>

            <div aria-hidden="true" class="relative mx-3 mt-[22px] h-px w-14 bg-fk">
              <span class="absolute -right-0.5 -top-[8px] text-[12px] text-fk">&#9654;</span>
            </div>

            <div class="flex flex-col gap-2.5">
              <div class="text-[11px] font-semibold uppercase tracking-[.06em] text-muted">
                Points to
              </div>
              {#each outgoing as foreignKey (foreignKey.name)}
                <div
                  class="flex w-[250px] flex-col gap-[3px] rounded-card border border-fk bg-bg px-3 py-[9px]"
                  animate:reorder
                >
                  <span class="font-mono text-[12.5px] font-medium">
                    {foreignKey.references_table}<span class="text-pk">.{foreignKey.references_columns.join(', ')}</span>
                  </span>
                  <span class="font-mono text-[11px] text-muted">
                    from {table}.{foreignKey.columns.join(', ')}
                  </span>
                  <span class="font-mono text-[11px] text-muted">
                    ON DELETE {foreignKey.on_delete} · ON UPDATE {foreignKey.on_update}
                  </span>
                </div>
              {:else}
                <span class="text-[12px] text-muted">None</span>
              {/each}
            </div>
          </div>
        {/if}
      </section>

      <section
        class="overflow-hidden rounded-section border border-border bg-surface"
        in:fadeIn
        out:fadeOut
      >
        <div class="flex items-center justify-between gap-2 border-b border-border px-3.5 py-3">
          <h2 class="text-[14px] font-semibold">DDL</h2>
          <CopyButton
            text={currentStructure.ddl ?? ''}
            label="Copy"
            size="sm"
            disabled={currentStructure.ddl === null}
            title="Copy DDL"
            shortcut="copy"
          />
        </div>
        {#if currentStructure.ddl !== null}
          <div class="flex items-stretch overflow-x-auto">
            <div
              class="ddl-gutter line-numbers sticky left-0 z-10 shrink-0 bg-surface pt-2.5 pr-2.5 pb-3.5 pl-3"
              style="width: {ddlGutterWidth}px"
              aria-hidden="true"
            >{ddlNumbers}</div>
            <pre class="ddl-code m-0 flex-1 px-3.5 pt-2.5 pb-3.5 text-muted">{@html highlightedDdl}</pre>
          </div>
        {:else}
          <div class="px-3.5 py-3 text-[12px] text-muted">DDL not available</div>
        {/if}
      </section>
    </div>
  </div>
{/if}

<style>
  /*
   * The DDL gutter and the code must share exact metrics, including a whole
   * number of pixels per line, or the numbers drift from their lines. The
   * gutter lives in the horizontal scroll container and sticks to its left.
   */
  .ddl-gutter,
  .ddl-code {
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
    font-size: 12.5px;
    line-height: 20px;
  }

  .ddl-gutter {
    white-space: pre;
    border-right: 1px solid var(--border);
  }
</style>
