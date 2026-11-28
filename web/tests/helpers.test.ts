import { describe, expect, it } from 'vitest';
import {
  compactPath,
  connectionAddress,
  engineCode,
  engineLabel,
  formatNumber,
  formatRelativeTime,
  prettyJson,
  redisKeyLabel,
} from '../src/lib/format';
import type { Connection } from '../src/lib/api/types';

const base: Connection = {
  id: 1,
  name: 'Demo',
  engine: 'postgres',
  host: 'localhost',
  port: 5432,
  username: 'postgres',
  database: 'shop',
  file_path: null,
  params: {},
  has_password: false,
  last_used_at: null,
  created_at: '2026-01-01 00:00:00',
  updated_at: '2026-01-01 00:00:00',
};

describe('formatNumber', () => {
  it('groups thousands and handles missing values', () => {
    expect(formatNumber(1234567)).toBe('1,234,567');
    expect(formatNumber(0)).toBe('0');
    expect(formatNumber(null)).toBe('\u2014');
    expect(formatNumber(Number.POSITIVE_INFINITY)).toBe('\u2014');
  });
});

describe('compactPath', () => {
  it('shortens home directories only', () => {
    expect(compactPath('/home/sam/data/app.db')).toBe('~/data/app.db');
    expect(compactPath('/Users/sam/app.db')).toBe('~/app.db');
    expect(compactPath('/var/lib/data.db')).toBe('/var/lib/data.db');
  });
});

describe('connectionAddress', () => {
  it('renders one line per engine', () => {
    expect(connectionAddress(base)).toBe('postgres · localhost:5432/shop');
    expect(connectionAddress({ ...base, engine: 'mysql', port: 3306, database: '' })).toBe(
      'mysql · localhost:3306',
    );
    expect(
      connectionAddress({
        ...base,
        engine: 'sqlite',
        host: null,
        port: null,
        file_path: '/home/sam/app.db',
      }),
    ).toBe('sqlite · ~/app.db');
    expect(
      connectionAddress({
        ...base,
        engine: 'redis',
        port: 6379,
        database: '0',
      }),
    ).toBe('redis · localhost:6379 · db0');
  });
});

describe('engine labels', () => {
  it('maps engine names to badges and labels', () => {
    expect(engineCode('postgres')).toBe('PG');
    expect(engineCode('mysql')).toBe('MY');
    expect(engineCode('sqlite')).toBe('SL');
    expect(engineCode('redis')).toBe('RD');
    expect(engineLabel('postgres')).toBe('PostgreSQL');
  });
});

describe('redisKeyLabel', () => {
  it('strips the group prefix', () => {
    expect(redisKeyLabel('user:42')).toBe('42');
    expect(redisKeyLabel('user:42:profile')).toBe('42:profile');
    expect(redisKeyLabel('plain')).toBe('plain');
    expect(redisKeyLabel('trailing:')).toBe('trailing:');
  });
});

describe('formatRelativeTime', () => {
  it('handles missing, invalid and recent timestamps', () => {
    expect(formatRelativeTime(null)).toBe('never');
    expect(formatRelativeTime('not a date')).toBe('not a date');
    expect(formatRelativeTime(new Date().toISOString())).toBe('just now');

    const twoHoursAgo = new Date(Date.now() - 2 * 3600 * 1000).toISOString();
    expect(formatRelativeTime(twoHoursAgo)).toBe('2h ago');

    const threeDaysAgo = new Date(Date.now() - 3 * 24 * 3600 * 1000).toISOString();
    expect(formatRelativeTime(threeDaysAgo)).toBe('3d ago');
  });

  it('treats a sqlite timestamp without a zone as utc', () => {
    const stamp = formatRelativeTime('2026-01-01 10:00:00');
    expect(stamp).not.toContain('Invalid');
  });
});

describe('prettyJson', () => {
  it('indents objects and falls back on unsupported values', () => {
    expect(prettyJson({ a: 1 })).toBe('{\n  "a": 1\n}');
    const circular: Record<string, unknown> = {};
    circular.self = circular;
    expect(typeof prettyJson(circular)).toBe('string');
  });
});
