import { describe, expect, it } from 'vitest';
import {
  displayValue,
  formatBytes,
  formatDuration,
  formatTtl,
  groupRedisKeys,
  rowsToCsv,
  typeCategory,
} from '../src/lib/format';
import type { RedisKeySummary } from '../src/lib/api/types';

describe('rowsToCsv', () => {
  it('joins the header and escapes separators, quotes and newlines', () => {
    const csv = rowsToCsv(['id', 'note'], [
      { id: 1, note: 'plain' },
      { id: 2, note: 'a,b' },
      { id: 3, note: 'say "hi"' },
      { id: 4, note: 'line\nbreak' },
      { id: 5, note: null },
    ]);

    expect(csv).toBe(
      [
        'id,note',
        '1,plain',
        '2,"a,b"',
        '3,"say ""hi"""',
        '4,"line\nbreak"',
        '5,',
      ].join('\r\n'),
    );
  });

  it('serialises object values as JSON and keeps numbers verbatim', () => {
    const csv = rowsToCsv(['value', 'count'], [{ value: { a: 1 }, count: -2.5 }]);
    expect(csv).toBe('value,count\r\n"{\n  ""a"": 1\n}",-2.5');
  });

  it('returns only the header for an empty result set', () => {
    expect(rowsToCsv(['a', 'b'], [])).toBe('a,b');
  });
});

describe('formatBytes', () => {
  it('formats bytes with binary units', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1024)).toBe('1 KB');
    expect(formatBytes(1536)).toBe('1.5 KB');
    expect(formatBytes(5 * 1024 * 1024)).toBe('5 MB');
    expect(formatBytes(1024 ** 3)).toBe('1 GB');
  });

  it('handles missing and invalid values', () => {
    expect(formatBytes(null)).toBe('\u2014');
    expect(formatBytes(undefined)).toBe('\u2014');
    expect(formatBytes(Number.NaN)).toBe('\u2014');
  });
});

describe('formatDuration', () => {
  it('picks a readable unit', () => {
    expect(formatDuration(0.4)).toBe('<1 ms');
    expect(formatDuration(18.4)).toBe('18 ms');
    expect(formatDuration(999)).toBe('999 ms');
    expect(formatDuration(1500)).toBe('1.5 s');
    expect(formatDuration(65_000)).toBe('1m 5s');
  });

  it('handles missing values', () => {
    expect(formatDuration(null)).toBe('\u2014');
  });
});

describe('displayValue', () => {
  it('marks null values', () => {
    expect(displayValue(null)).toEqual({ text: 'NULL', kind: 'null' });
    expect(displayValue(undefined)).toEqual({ text: 'NULL', kind: 'null' });
  });

  it('marks booleans', () => {
    expect(displayValue(true)).toEqual({ text: 'true', kind: 'bool' });
    expect(displayValue(false)).toEqual({ text: 'false', kind: 'bool' });
  });

  it('keeps numbers unformatted and types them', () => {
    expect(displayValue(12480)).toEqual({ text: '12480', kind: 'number' });
    expect(displayValue(-0.5)).toEqual({ text: '-0.5', kind: 'number' });
  });

  it('pretty prints objects as json', () => {
    expect(displayValue({ a: 1 })).toEqual({ text: '{\n  "a": 1\n}', kind: 'json' });
    expect(displayValue('text')).toEqual({ text: 'text', kind: 'text' });
  });
});

const key = (name: string): RedisKeySummary => ({ key: name, type: 'string', ttl_ms: null });

describe('groupRedisKeys', () => {

  it('groups by the prefix before the first colon', () => {
    const groups = groupRedisKeys([
      key('user:1'),
      key('user:2'),
      key('session:abc'),
      key('plain'),
      key(':leading'),
    ]);

    expect(groups.map((group) => group.prefix)).toEqual(['user', 'session', 'misc']);
    expect(groups[0].keys.map((entry) => entry.key)).toEqual(['user:1', 'user:2']);
    expect(groups[2].keys.map((entry) => entry.key)).toEqual(['plain', ':leading']);
  });

  it('returns an empty list when there are no keys', () => {
    expect(groupRedisKeys([])).toEqual([]);
  });
});

describe('typeCategory', () => {
  it('classifies postgres and mysql type names', () => {
    expect(typeCategory('bigint')).toBe('number');
    expect(typeCategory('numeric(10,2)')).toBe('number');
    expect(typeCategory('double precision')).toBe('number');
    expect(typeCategory('character varying(255)')).toBe('text');
    expect(typeCategory('uuid')).toBe('text');
    expect(typeCategory('timestamp with time zone')).toBe('date');
    expect(typeCategory('interval')).toBe('date');
    expect(typeCategory('boolean')).toBe('bool');
    expect(typeCategory('jsonb')).toBe('json');
    expect(typeCategory('bytea')).toBe('binary');
    expect(typeCategory('int(11)')).toBe('number');
    expect(typeCategory('')).toBe('other');
  });
});

describe('formatTtl', () => {
  it('formats ttl durations and the no-expiry case', () => {
    expect(formatTtl(null)).toBe('no expiry');
    expect(formatTtl(-1)).toBe('no expiry');
    expect(formatTtl(500)).toBe('500 ms');
    expect(formatTtl(30_000)).toBe('30s');
    expect(formatTtl(90_000)).toBe('1m 30s');
    expect(formatTtl(3_600_000)).toBe('1h 0m');
    expect(formatTtl(90_000_000)).toBe('1d 1h');
  });
});
