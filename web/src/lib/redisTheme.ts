/**
 * Redis type colours. The `--redis-*` tokens live in app.css and are exposed
 * to Tailwind as `text-redis-*` / `border-redis-*`, so components never need
 * a hex value.
 */

import type { RedisType } from './api/types';

const TYPE_CLASSES: Record<RedisType, string> = {
  string: 'border-redis-string text-redis-string',
  hash: 'border-redis-hash text-redis-hash',
  list: 'border-redis-list text-redis-list',
  set: 'border-redis-set text-redis-set',
  zset: 'border-redis-zset text-redis-zset',
  stream: 'border-redis-stream text-redis-stream',
  none: 'border-border text-faint',
};

/** Border + text colour for a key type badge. */
export function redisTypeClass(type: RedisType): string {
  return TYPE_CLASSES[type];
}

/** Compact uppercase badge label; `none` means the key disappeared mid-scan. */
export function redisTypeLabel(type: RedisType): string {
  return type === 'none' ? 'MISSING' : type.toUpperCase();
}
