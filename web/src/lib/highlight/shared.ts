/** Token helpers shared by the SQL and Redis highlighters. */

export type TokenClass =
  | 'syntax-keyword'
  | 'syntax-type'
  | 'syntax-function'
  | 'syntax-string'
  | 'syntax-number'
  | 'syntax-comment'
  | 'syntax-operator'
  | 'syntax-punct'
  | 'syntax-ident'
  | 'syntax-variable'
  | 'syntax-command';

const ESCAPES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (character) => ESCAPES[character]);
}

/** Wrap source text in one highlight span, escaping it first. */
export function tokenSpan(tokenClass: TokenClass, source: string): string {
  return `<span class="${tokenClass}">${escapeHtml(source)}</span>`;
}
