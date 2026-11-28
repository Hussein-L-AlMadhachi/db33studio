<script lang="ts">
  import { errorMessage } from '../../api/client';
  import type { Connection, ConnectionInput, Engine, TestResult } from '../../api/types';
  import { formatDuration } from '../../format';
  import { registerShortcut, shortcutTitle } from '../../shortcuts';
  import { FAST, fadeOut, flyIn } from '../../motion';
  import { connections } from '../../stores/connections.svelte';
  import { toast } from '../../stores/toast.svelte';
  import { workspace } from '../../stores/workspace.svelte';
  import ThemeToggle from '../layout/ThemeToggle.svelte';
  import Button from '../ui/Button.svelte';
  import Icon from '../ui/Icon.svelte';
  import Modal from '../ui/Modal.svelte';
  import ConnectionForm from './ConnectionForm.svelte';
  import EnginePicker from './EnginePicker.svelte';
  import SavedConnections from './SavedConnections.svelte';
  import {
    createDraft,
    draftFromConnection,
    toConnectionInput,
    validateDraft,
    type ConnectionDraft,
    type DraftErrors,
    type DraftField,
  } from './engines';

  // The title-bar chip opens the screen on the active connection; the rail's
  // plus button and the first run open a blank form.
  const initial =
    workspace.connectionViewSelection === null
      ? null
      : (connections.list.find((item) => item.id === workspace.connectionViewSelection) ??
        null);

  let selected = $state<number | 'new'>(initial ? initial.id : 'new');
  let draft = $state<ConnectionDraft>(
    initial ? draftFromConnection(initial) : createDraft('postgres'),
  );
  let testing = $state(false);
  let saving = $state(false);
  let savingAction = $state<'save' | 'connect'>('save');
  let testResult = $state<TestResult | null>(null);
  let error = $state<string | null>(null);
  let touched = $state<Partial<Record<DraftField, boolean>>>({});
  let submitted = $state(false);
  let deleteTarget = $state<Connection | null>(null);
  let deleting = $state(false);

  const selectedConnection = $derived(
    selected === 'new'
      ? null
      : (connections.list.find((item) => item.id === selected) ?? null),
  );
  const editing = $derived(selectedConnection !== null);
  const hasStoredPassword = $derived(selectedConnection?.has_password === true);
  const errors = $derived(validateDraft(draft));
  const valid = $derived(Object.keys(errors).length === 0);

  const visibleErrors = $derived.by<DraftErrors>(() => {
    if (submitted) return errors;
    const shown: DraftErrors = {};
    for (const field of Object.keys(errors) as DraftField[]) {
      if (touched[field]) shown[field] = errors[field];
    }
    return shown;
  });

  const statusText = $derived.by(() => {
    const result = testResult;
    if (!result) return '';
    if (!result.ok) return result.message;
    return ['Connection OK', result.version, formatDuration(result.latency_ms)]
      .filter((part): part is string => typeof part === 'string' && part.length > 0)
      .join(' · ');
  });

  function resetForm(engine: Engine): void {
    selected = 'new';
    draft = createDraft(engine);
    testResult = null;
    error = null;
    touched = {};
    submitted = false;
  }

  function change(patch: Partial<ConnectionDraft>): void {
    draft = { ...draft, ...patch };
    testResult = null;
    error = null;
  }

  function pickEngine(engine: Engine): void {
    if (engine === draft.engine) return;
    // Engine defaults change; a name the user already typed is kept.
    draft = createDraft(engine, draft.name);
    testResult = null;
    error = null;
    touched = {};
    submitted = false;
  }

  function touch(field: DraftField): void {
    touched = { ...touched, [field]: true };
  }

  function selectConnection(connection: Connection): void {
    selected = connection.id;
    draft = draftFromConnection(connection);
    testResult = null;
    error = null;
    touched = {};
    submitted = false;
  }

  function newConnection(): void {
    resetForm(draft.engine);
  }

  function cancel(): void {
    workspace.setShowConnections(false);
  }

  async function runTest(): Promise<void> {
    if (!valid || testing || saving) return;
    testing = true;
    error = null;
    try {
      testResult = await connections.test(toConnectionInput(draft));
    } finally {
      testing = false;
    }
  }

  async function save(connectAfter: boolean): Promise<void> {
    submitted = true;
    if (!valid || saving || testing) return;

    saving = true;
    savingAction = connectAfter ? 'connect' : 'save';
    error = null;
    // Keep the screen open when saving without connecting, including on the
    // first run where an empty connection list was what showed this screen.
    if (!connectAfter) workspace.setShowConnections(true);
    try {
      const input = toConnectionInput(draft);
      let saved: Connection;

      if (selected === 'new') {
        saved = await connections.create(input);
      } else {
        const patch: Partial<ConnectionInput> = { ...input };
        // A blank password means "keep the stored one" when patching.
        if (!draft.password) delete patch.password;
        saved = await connections.update(selected, patch);
      }

      selected = saved.id;
      draft = draftFromConnection(saved);
      toast.push('Connection saved', 'ok');

      if (connectAfter) {
        connections.setActive(saved.id);
        workspace.setShowConnections(false);
      } else {
        workspace.openConnectionView(saved.id);
      }
    } catch (cause) {
      error = errorMessage(cause);
    } finally {
      saving = false;
    }
  }

  async function confirmDelete(): Promise<void> {
    const target = deleteTarget;
    if (!target || deleting) return;

    deleting = true;
    error = null;
    try {
      await connections.remove(target.id);
      if (selected === target.id) resetForm(draft.engine);
      deleteTarget = null;
      toast.push('Connection deleted', 'ok');
    } catch (cause) {
      error = errorMessage(cause);
      deleteTarget = null;
    } finally {
      deleting = false;
    }
  }

  function closeDeleteModal(): void {
    if (deleting) return;
    deleteTarget = null;
  }

  // Form actions. The dialog that confirms a delete keeps its own Escape/Enter.
  $effect(() => {
    const cleanups = [
      registerShortcut('testConnection', () => void runTest(), {
        active: () => valid && !saving,
      }),
      registerShortcut('saveConnection', () => void save(false), {
        active: () => valid && !testing,
      }),
      registerShortcut('submit', () => void save(true), { active: () => valid && !testing }),
      registerShortcut('cancel', cancel, { active: () => connections.list.length > 0 }),
    ];

    return () => {
      for (const cleanup of cleanups) cleanup();
    };
  });
</script>

<div class="h-full overflow-y-auto bg-bg text-text">
  <div class="flex min-h-full flex-col min-[900px]:flex-row">
    <SavedConnections
      connections={connections.list}
      selectedId={selected}
      onSelect={selectConnection}
      onNew={newConnection}
      onDelete={(connection) => (deleteTarget = connection)}
    />

    <main
      class="flex min-w-0 flex-1 justify-center px-6 py-8 min-[900px]:flex-[999_1_560px] min-[900px]:px-10 min-[900px]:py-12"
    >
      <div class="flex w-full max-w-[640px] flex-col gap-7">
        <div class="flex items-start justify-between gap-4">
          <div>
            <h1 class="mb-1.5 text-[22px] font-semibold leading-tight text-text">
              {editing ? 'Edit connection' : 'New connection'}
            </h1>
            <p class="text-muted">Pick an engine, fill in the details, test, connect.</p>
          </div>
          <ThemeToggle />
        </div>

        <EnginePicker value={draft.engine} onChange={pickEngine} />

        <ConnectionForm
          {draft}
          errors={visibleErrors}
          {editing}
          {hasStoredPassword}
          onChange={change}
          onBlur={touch}
        />

        {#if error}
          <div
            role="alert"
            class="flex items-start gap-2 rounded-card border border-bad/40 bg-bad/10 px-3 py-2.5 text-[12.5px] text-bad"
            in:flyIn={{ y: -3, duration: FAST }}
            out:fadeOut
          >
            <Icon name="alert" size={14} class="mt-0.5 shrink-0" />
            <span class="min-w-0 break-words text-text">{error}</span>
          </div>
        {/if}

        <div class="flex flex-wrap items-center gap-2.5">
          {#if testResult}
            <span
              role="status"
              class="flex min-w-0 items-center gap-2 text-[12.5px] {testResult.ok
                ? 'text-ok'
                : 'text-bad'}"
              in:flyIn={{ y: -3, duration: FAST }}
              out:fadeOut
            >
              <span
                class="h-2 w-2 shrink-0 rounded-full {testResult.ok ? 'bg-ok' : 'bg-bad'}"
              ></span>
              <span class="line-clamp-2 min-w-0 break-words" title={statusText}>{statusText}</span>
            </span>
          {/if}

          <div class="flex-1"></div>

          {#if connections.list.length > 0}
            <Button
              size="lg"
              variant="ghost"
              title={shortcutTitle('cancel', 'Cancel')}
              onclick={cancel}>Cancel</Button
            >
          {/if}
          <Button
            size="lg"
            loading={testing}
            disabled={!valid || saving}
            title={shortcutTitle('testConnection', 'Test connection')}
            onclick={() => void runTest()}
          >
            Test
          </Button>
          <Button
            size="lg"
            loading={saving && savingAction === 'save'}
            disabled={!valid || testing}
            title={shortcutTitle('saveConnection', 'Save connection')}
            onclick={() => void save(false)}
          >
            Save
          </Button>
          <Button
            size="lg"
            variant="primary"
            loading={saving && savingAction === 'connect'}
            disabled={!valid || testing}
            title={shortcutTitle('submit', 'Save and connect')}
            onclick={() => void save(true)}
          >
            Save &amp; connect
          </Button>
        </div>
      </div>
    </main>
  </div>

  <Modal
    open={deleteTarget !== null}
    title="Delete connection?"
    width={420}
    onClose={closeDeleteModal}
  >
    <p class="text-[13px] leading-relaxed text-muted">
      This only removes it from this app.
    </p>
    {#snippet footer()}
      <Button
        disabled={deleting}
        title={shortcutTitle('cancel', 'Cancel')}
        onclick={closeDeleteModal}>Cancel</Button
      >
      <Button variant="danger" loading={deleting} onclick={() => void confirmDelete()}>
        Delete
      </Button>
    {/snippet}
  </Modal>
</div>
