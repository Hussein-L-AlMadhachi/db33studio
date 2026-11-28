import { apiDelete, apiGet, apiPost } from './client';
import type {
  RedisCommandResponse,
  RedisKeyDetail,
  RedisKeysResponse,
  RedisType,
} from './types';

export interface RedisScanQuery {
  pattern?: string;
  type?: RedisType | null;
  cursor?: string;
  count?: number;
}

export interface RedisKeyQuery {
  key: string;
  cursor?: string;
  count?: number;
}

export async function scanKeys(
  connectionId: number,
  query: RedisScanQuery = {},
): Promise<RedisKeysResponse> {
  return apiGet<RedisKeysResponse>(`/connections/${connectionId}/redis/keys`, {
    pattern: query.pattern,
    type: query.type,
    cursor: query.cursor,
    count: query.count,
  });
}

export async function fetchKey(
  connectionId: number,
  query: RedisKeyQuery,
): Promise<RedisKeyDetail> {
  return apiGet<RedisKeyDetail>(`/connections/${connectionId}/redis/key`, {
    key: query.key,
    cursor: query.cursor,
    count: query.count,
  });
}

export async function runRedisCommand(
  connectionId: number,
  command: string,
): Promise<RedisCommandResponse> {
  return apiPost<RedisCommandResponse>(`/connections/${connectionId}/redis/command`, {
    command,
  });
}

export async function setKeyTtl(
  connectionId: number,
  key: string,
  ttlSeconds: number,
): Promise<void> {
  await apiPost<{ ok: boolean }>(`/connections/${connectionId}/redis/ttl`, {
    key,
    ttl_seconds: ttlSeconds,
  });
}

export async function renameKey(
  connectionId: number,
  key: string,
  newKey: string,
): Promise<void> {
  await apiPost<{ ok: boolean }>(`/connections/${connectionId}/redis/rename`, {
    key,
    new_key: newKey,
  });
}

export async function deleteKey(connectionId: number, key: string): Promise<boolean> {
  const data = await apiDelete<{ deleted: boolean }>(
    `/connections/${connectionId}/redis/key`,
    { key },
  );
  return data.deleted;
}
