import type {
  Connection,
  ConnectionInput,
  ConnectionParams,
  Engine,
} from '../../api/types';

/** Card metadata for the engine picker. */
export interface EngineOption {
  engine: Engine;
  code: string;
  label: string;
  hint: string;
}

export const ENGINE_OPTIONS: EngineOption[] = [
  { engine: 'postgres', code: 'PG', label: 'PostgreSQL', hint: 'Server · 5432' },
  { engine: 'mysql', code: 'MY', label: 'MySQL', hint: 'Server · 3306' },
  { engine: 'sqlite', code: 'SL', label: 'SQLite', hint: 'Local file' },
  { engine: 'redis', code: 'RD', label: 'Redis', hint: 'Key-value · 6379' },
];

/** Form state for one connection. Everything stays a string so inputs bind cleanly. */
export interface ConnectionDraft {
  name: string;
  engine: Engine;
  host: string;
  port: string;
  username: string;
  password: string;
  database: string;
  filePath: string;
  ssl: boolean;
  readOnly: boolean;
}

export type DraftField = 'name' | 'host' | 'port' | 'username' | 'database' | 'filePath';

export type DraftErrors = Partial<Record<DraftField, string>>;

interface EngineDefaults {
  host: string;
  port: string;
  username: string;
  database: string;
}

const ENGINE_DEFAULTS: Record<Engine, EngineDefaults> = {
  postgres: { host: 'localhost', port: '5432', username: 'postgres', database: 'postgres' },
  mysql: { host: 'localhost', port: '3306', username: 'root', database: '' },
  sqlite: { host: '', port: '', username: '', database: '' },
  redis: { host: 'localhost', port: '6379', username: '', database: '0' },
};

export function isNetworkEngine(engine: Engine): boolean {
  return engine !== 'sqlite';
}

export function createDraft(engine: Engine, name = ''): ConnectionDraft {
  const defaults = ENGINE_DEFAULTS[engine];
  return {
    name,
    engine,
    host: defaults.host,
    port: defaults.port,
    username: defaults.username,
    password: '',
    database: defaults.database,
    filePath: '',
    ssl: false,
    readOnly: false,
  };
}

export function draftFromConnection(connection: Connection): ConnectionDraft {
  const defaults = createDraft(connection.engine, connection.name);
  return {
    ...defaults,
    name: connection.name,
    host: connection.host ?? defaults.host,
    port: connection.port === null ? defaults.port : String(connection.port),
    username: connection.username ?? '',
    database: connection.database ?? '',
    filePath: connection.file_path ?? '',
    ssl: connection.params.ssl === true,
    readOnly: connection.params.read_only === true,
  };
}

function isPort(value: string): boolean {
  if (!/^\d+$/.test(value.trim())) return false;
  const port = Number(value);
  return port >= 1 && port <= 65535;
}

function isRedisDatabase(value: string): boolean {
  if (!/^\d+$/.test(value.trim())) return false;
  const index = Number(value);
  return index >= 0 && index <= 15;
}

export function validateDraft(draft: ConnectionDraft): DraftErrors {
  const errors: DraftErrors = {};
  if (draft.name.trim() === '') errors.name = 'Name is required';

  if (draft.engine === 'sqlite') {
    const path = draft.filePath.trim();
    if (!path) errors.filePath = 'Database file is required';
    else if (!path.startsWith('/')) errors.filePath = 'Use an absolute path, e.g. /home/you/data.db';
    return errors;
  }

  if (draft.host.trim() === '') errors.host = 'Host is required';
  if (!isPort(draft.port)) errors.port = 'Enter a port from 1 to 65535';

  if (draft.engine === 'redis') {
    if (!isRedisDatabase(draft.database)) errors.database = 'Enter a number from 0 to 15';
  } else if (draft.database.trim() === '') {
    errors.database = 'Database is required';
  }

  return errors;
}

/** The draft as an API payload. A blank password is omitted, never sent as "". */
export function toConnectionInput(draft: ConnectionDraft): ConnectionInput {
  const name = draft.name.trim();

  if (draft.engine === 'sqlite') {
    const params: ConnectionParams = { read_only: draft.readOnly };
    return { name, engine: 'sqlite', file_path: draft.filePath.trim(), params };
  }

  const input: ConnectionInput = {
    name,
    engine: draft.engine,
    host: draft.host.trim(),
    port: Number(draft.port),
    username: draft.username.trim(),
    database: draft.database.trim(),
    params: { ssl: draft.ssl },
  };
  if (draft.password !== '') input.password = draft.password;
  return input;
}

/** Preview only: the password is never part of a URL. */
export function previewUrl(draft: ConnectionDraft): string {
  if (draft.engine === 'sqlite') {
    const path = draft.filePath.trim();
    if (!path) return 'sqlite:///';
    return `sqlite://${path.startsWith('/') ? path : `/${path}`}`;
  }

  const defaults = ENGINE_DEFAULTS[draft.engine];
  const host = draft.host.trim() || defaults.host;
  const port = draft.port.trim() || defaults.port;
  const user = draft.username.trim();
  const credentials = user ? `${user}@` : '';

  if (draft.engine === 'redis') {
    const index = draft.database.trim() || '0';
    return `redis://${credentials}${host}:${port}/${index}`;
  }

  return `${draft.engine}://${credentials}${host}:${port}/${draft.database.trim()}`;
}
