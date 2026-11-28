/**
 * TypeScript mirrors of the payload shapes in docs/CONTRACT.md.
 * Everything here describes the `data` object of the API envelope.
 */

export type Engine = 'postgres' | 'mysql' | 'sqlite' | 'redis';

export interface ConnectionParams {
  ssl?: boolean;
  read_only?: boolean;
}

export interface Connection {
  id: number;
  name: string;
  engine: Engine;
  host: string | null;
  port: number | null;
  username: string | null;
  /** Database name; for Redis the logical database index as a string. */
  database: string | null;
  /** SQLite only. */
  file_path: string | null;
  params: ConnectionParams;
  has_password: boolean;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConnectionInput {
  name: string;
  engine: Engine;
  host?: string | null;
  port?: number | null;
  username?: string | null;
  password?: string | null;
  database?: string | null;
  file_path?: string | null;
  params?: ConnectionParams | null;
}

export interface TestResult {
  ok: boolean;
  message: string;
  version: string | null;
  latency_ms: number;
}

export interface TableSummary {
  name: string;
  kind: 'table' | 'view';
  row_estimate: number | null;
}

export interface EnumInfo {
  name: string;
  values: string[];
}

export interface SchemaInfo {
  name: string;
  tables: TableSummary[];
  enums: EnumInfo[];
}

export interface SchemaStats {
  tables: number;
  views: number;
  enums: number;
  size_bytes: number | null;
}

export interface SchemaTree {
  engine: Engine;
  database: string | null;
  server_version: string;
  schemas: SchemaInfo[];
  stats: SchemaStats;
}

export interface TableColumn {
  name: string;
  data_type: string;
  nullable: boolean;
  default: string | null;
  is_primary_key: boolean;
  is_foreign_key: boolean;
  /** "customers.id" when the column is a foreign key. */
  references: string | null;
}

export type Row = Record<string, unknown>;

export interface TableData {
  columns: TableColumn[];
  rows: Row[];
  total_rows: number;
  returned_rows: number;
  limit: number;
  offset: number;
  duration_ms: number;
}

export interface StructureColumn {
  name: string;
  data_type: string;
  nullable: boolean;
  default: string | null;
  is_primary_key: boolean;
  is_foreign_key: boolean;
  is_indexed: boolean;
  check: string | null;
  comment: string | null;
}

export type ConstraintKind = 'PRIMARY KEY' | 'FOREIGN KEY' | 'UNIQUE' | 'CHECK';

export interface ConstraintInfo {
  name: string;
  kind: ConstraintKind;
  definition: string;
}

export interface IndexInfo {
  name: string;
  method: string;
  unique: boolean;
  definition: string;
  size_bytes: number | null;
}

export interface OutgoingForeignKey {
  name: string;
  columns: string[];
  references_table: string;
  references_columns: string[];
  on_delete: string;
  on_update: string;
}

export interface IncomingForeignKey {
  name: string;
  table: string;
  columns: string[];
  on_delete: string;
}

export interface ForeignKeys {
  outgoing: OutgoingForeignKey[];
  incoming: IncomingForeignKey[];
}

export interface TableStructure {
  ddl: string | null;
  columns: StructureColumn[];
  constraints: ConstraintInfo[];
  indexes: IndexInfo[];
  foreign_keys: ForeignKeys;
}

export interface ResultColumn {
  name: string;
  data_type: string;
}

export interface StatementResult {
  /** Stable across runs for the same statement text; keys the result tabs. */
  id: string;
  columns: ResultColumn[];
  rows: Row[];
  row_count: number;
  duration_ms: number;
  command: string | null;
  truncated: boolean;
}

export interface QueryResponse {
  statements: StatementResult[];
  duration_ms: number;
}

export type RedisType = 'string' | 'hash' | 'list' | 'set' | 'zset' | 'stream' | 'none';

export interface RedisKeySummary {
  key: string;
  type: RedisType;
  ttl_ms: number | null;
}

export interface RedisKeysResponse {
  /** "0" when the scan is finished. */
  cursor: string;
  keys: RedisKeySummary[];
  scanned: number;
  total_keys: number | null;
  used_memory_human: string | null;
  version: string | null;
  duration_ms: number;
}

export interface RedisEntry {
  a: string;
  b: string;
}

export interface RedisKeyDetail {
  key: string;
  type: RedisType;
  ttl_ms: number | null;
  encoding: string | null;
  memory_bytes: number | null;
  length: number | null;
  /** Headers for `entries`, e.g. ["Format", "Value"]. */
  columns: [string, string];
  entries: RedisEntry[];
  has_more: boolean;
  cursor: string;
  duration_ms: number;
}

export type RedisResultType = 'string' | 'integer' | 'array' | 'status' | 'nil';

export interface RedisCommandResponse {
  result_type: RedisResultType;
  value: unknown;
  duration_ms: number;
}
