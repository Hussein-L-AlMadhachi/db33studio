import { apiPost } from './client';
import type { QueryResponse } from './types';

export async function runQuery(
  connectionId: number,
  sql: string,
  limit = 1000,
): Promise<QueryResponse> {
  return apiPost<QueryResponse>(`/connections/${connectionId}/query`, { sql, limit });
}
