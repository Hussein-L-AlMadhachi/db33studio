<script lang="ts">
  import Field from '../ui/Field.svelte';
  import Icon from '../ui/Icon.svelte';
  import Input from '../ui/Input.svelte';
  import { fadeIn, fadeOut, slideIn, slideOut } from '../../motion';
  import {
    isNetworkEngine,
    previewUrl,
    type ConnectionDraft,
    type DraftErrors,
    type DraftField,
  } from './engines';

  interface Props {
    draft: ConnectionDraft;
    errors: DraftErrors;
    editing: boolean;
    hasStoredPassword: boolean;
    onChange: (patch: Partial<ConnectionDraft>) => void;
    onBlur: (field: DraftField) => void;
  }

  let { draft, errors, editing, hasStoredPassword, onChange, onBlur }: Props = $props();

  const isNetwork = $derived(isNetworkEngine(draft.engine));
  const isSql = $derived(draft.engine === 'postgres' || draft.engine === 'mysql');
  const isRedis = $derived(draft.engine === 'redis');
  const url = $derived(previewUrl(draft));

  const databaseLabel = $derived(isRedis ? 'Logical DB index' : 'Database');
  const passwordHint = $derived(
    editing && hasStoredPassword ? 'Leave blank to keep the saved password' : undefined,
  );
  const passwordPlaceholder = $derived(
    editing && hasStoredPassword ? 'unchanged' : isRedis ? 'none' : undefined,
  );

  const checkboxClass =
    'h-4 w-4 shrink-0 cursor-pointer rounded border-border bg-bg [accent-color:var(--accent)]';
</script>

<section
  class="flex flex-col gap-4 rounded-section border border-border bg-surface p-[22px]"
>
  {#if editing}
    <div
      class="flex items-start gap-2 rounded-card bg-raised px-3 py-2 text-muted"
      in:fadeIn
      out:fadeOut
    >
      <Icon name="pencil" size={14} class="mt-0.5 shrink-0 text-accent" />
      <p class="text-[12px] leading-relaxed">
        Editing a saved connection. Changes are stored in the local config file.
      </p>
    </div>
  {/if}

  <Field label="Connection name" id="connection-name" error={errors.name}>
    <Input
      id="connection-name"
      size="lg"
      value={draft.name}
      placeholder="e.g. shop_dev"
      invalid={Boolean(errors.name)}
      onInput={(value) => onChange({ name: value })}
      onBlur={() => onBlur('name')}
    />
  </Field>

  {#if isNetwork}
    <!-- The engine decides which fields exist: slide the group's height so the
         form grows, and let only the user/password pair cross-fade in place. -->
    <div class="flex flex-col gap-4" in:slideIn out:slideOut>
      <div class="grid grid-cols-[minmax(0,3fr)_minmax(0,1fr)] gap-3">
        <Field label="Host" id="connection-host" error={errors.host}>
          <Input
            id="connection-host"
            size="lg"
            mono
            value={draft.host}
            placeholder="localhost"
            invalid={Boolean(errors.host)}
            onInput={(value) => onChange({ host: value })}
            onBlur={() => onBlur('host')}
          />
        </Field>
        <Field label="Port" id="connection-port" error={errors.port}>
          <Input
            id="connection-port"
            size="lg"
            mono
            type="number"
            value={draft.port}
            placeholder="5432"
            invalid={Boolean(errors.port)}
            onInput={(value) => onChange({ port: value })}
            onBlur={() => onBlur('port')}
          />
        </Field>
      </div>

      {#if isSql}
        <div class="grid grid-cols-2 gap-3" in:fadeIn out:fadeOut>
          <Field label="User" id="connection-user" error={errors.username}>
            <Input
              id="connection-user"
              size="lg"
              mono
              value={draft.username}
              placeholder="postgres"
              invalid={Boolean(errors.username)}
              onInput={(value) => onChange({ username: value })}
              onBlur={() => onBlur('username')}
            />
          </Field>
          <Field label="Password" id="connection-password" hint={passwordHint}>
            <Input
              id="connection-password"
              size="lg"
              mono
              type="password"
              value={draft.password}
              placeholder={passwordPlaceholder}
              onInput={(value) => onChange({ password: value })}
            />
          </Field>
        </div>
      {:else}
        <div class="grid grid-cols-2 gap-3" in:fadeIn out:fadeOut>
          <Field label="Username (ACL, optional)" id="connection-user">
            <Input
              id="connection-user"
              size="lg"
              mono
              value={draft.username}
              placeholder="default"
              onInput={(value) => onChange({ username: value })}
            />
          </Field>
          <Field label="Password (optional)" id="connection-password" hint={passwordHint}>
            <Input
              id="connection-password"
              size="lg"
              mono
              type="password"
              value={draft.password}
              placeholder={passwordPlaceholder}
              onInput={(value) => onChange({ password: value })}
            />
          </Field>
        </div>
      {/if}

      <Field
        label={databaseLabel}
        id="connection-database"
        error={errors.database}
        hint={isRedis ? 'Redis logical database, 0 to 15' : undefined}
      >
        <Input
          id="connection-database"
          size="lg"
          mono
          type={isRedis ? 'number' : 'text'}
          value={draft.database}
          placeholder={isRedis ? '0' : 'my_database'}
          invalid={Boolean(errors.database)}
          onInput={(value) => onChange({ database: value })}
          onBlur={() => onBlur('database')}
        />
      </Field>

      <label class="flex items-center gap-2.5 text-[13px] text-text">
        <input
          type="checkbox"
          class={checkboxClass}
          checked={draft.ssl}
          onchange={(event) => onChange({ ssl: event.currentTarget.checked })}
        />
        Use SSL / TLS
      </label>
    </div>
  {:else}
    <div class="flex flex-col gap-4" in:slideIn out:slideOut>
      <Field
        label="Database file"
        id="connection-file"
        error={errors.filePath}
        hint="Absolute path on the machine running the server"
      >
        <Input
          id="connection-file"
          size="lg"
          mono
          value={draft.filePath}
          placeholder="/home/you/data.db"
          invalid={Boolean(errors.filePath)}
          onInput={(value) => onChange({ filePath: value })}
          onBlur={() => onBlur('filePath')}
        />
      </Field>

      <label class="flex items-center gap-2.5 text-[13px] text-text">
        <input
          type="checkbox"
          class={checkboxClass}
          checked={draft.readOnly}
          onchange={(event) => onChange({ readOnly: event.currentTarget.checked })}
        />
        Open read-only
      </label>
    </div>
  {/if}

  <div class="flex items-center gap-2 rounded-card bg-raised px-3 py-2.5">
    <span class="shrink-0 text-[12px] text-muted">URL</span>
    <span class="mono min-w-0 flex-1 truncate" title={url}>{url}</span>
  </div>
</section>
