import { apiDelete, apiGet, apiPatch, apiPost } from './client';
import type { Connection, ConnectionInput, TestResult } from './types';

export interface ConnectionListResponse {
  connections: Connection[];
}

export interface ConnectionResponse {
  connection: Connection;
}

export async function listConnections(): Promise<Connection[]> {
  const data = await apiGet<ConnectionListResponse>('/connections');
  return data.connections;
}

export async function createConnection(input: ConnectionInput): Promise<Connection> {
  const data = await apiPost<ConnectionResponse>('/connections', input);
  return data.connection;
}

export async function updateConnection(
  id: number,
  patch: Partial<ConnectionInput>,
): Promise<Connection> {
  const data = await apiPatch<ConnectionResponse>(`/connections/${id}`, patch);
  return data.connection;
}

export async function deleteConnection(id: number): Promise<void> {
  await apiDelete<{ deleted: boolean }>(`/connections/${id}`);
}

export async function touchConnection(id: number): Promise<void> {
  await apiPost<{ ok: boolean }>(`/connections/${id}/touch`);
}

export function testConnection(input: ConnectionInput): Promise<TestResult> {
  return apiPost<TestResult>('/connections/test', input);
}

export function testSavedConnection(id: number): Promise<TestResult> {
  return apiPost<TestResult>(`/connections/${id}/test`);
}
