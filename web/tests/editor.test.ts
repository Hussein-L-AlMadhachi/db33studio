import { describe, expect, it } from 'vitest';
import { runTarget } from '../src/lib/editor';

const sql = 'SELECT 1;\nSELECT 2;\nSELECT 3;';

describe('runTarget', () => {
  it('returns the whole buffer when nothing is selected', () => {
    expect(runTarget(sql, 0, 0)).toBe(sql);
  });

  it('returns only the selected range', () => {
    const start = sql.indexOf('SELECT 2');
    expect(runTarget(sql, start, start + 'SELECT 2;'.length)).toBe('SELECT 2;');
  });

  it('normalises a backwards selection', () => {
    const start = sql.indexOf('SELECT 3');
    const end = start + 'SELECT 3;'.length;
    expect(runTarget(sql, end, start)).toBe('SELECT 3;');
  });

  it('keeps a multi-line selection intact including its leading newline', () => {
    const start = sql.indexOf('SELECT 1;');
    const end = sql.indexOf('SELECT 2;');
    expect(runTarget(sql, start, end)).toBe('SELECT 1;\n');
  });

  it('falls back to the whole buffer for a whitespace-only selection', () => {
    const newline = sql.indexOf('\n');
    expect(runTarget(sql, newline, newline + 1)).toBe(sql);
  });

  it('returns the whole buffer when the selection covers everything', () => {
    expect(runTarget(sql, 0, sql.length)).toBe(sql);
  });
});
