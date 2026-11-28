import { apiGet } from './client';
import type { SchemaTree, TableData, TableStructure } from './types';

export async function fetchTree(connectionId: number): Promise<SchemaTree> {
  return apiGet<SchemaTree>(`/connections/${connectionId}/tree`);
}

export interface TableDataQuery {
  schema: string | null;
  table: string;
  where?: string | null;
  orderBy?: string | null;
  limit?: number;
  offset?: number;
}

export async function fetchTableData(
  connectionId: number,
  query: TableDataQuery,
): Promise<TableData> {
  return apiGet<TableData>(`/connections/${connectionId}/table`, {
    schema: query.schema,
    table: query.table,
    where: query.where,
    order_by: query.orderBy,
    limit: query.limit,
    offset: query.offset,
  });
}

export async function fetchTableStructure(
  connectionId: number,
  schema: string | null,
  table: string,
): Promise<TableStructure> {
  return apiGet<TableStructure>(`/connections/${connectionId}/table/structure`, {
    schema,
    table,
  });
}
