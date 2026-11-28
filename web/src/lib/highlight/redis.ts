/**
 * Redis command highlighting for the query editor.
 *
 * The command bar accepts one command per line, so the first word of every line
 * is the command itself and the rest is arguments.
 */
import { escapeHtml, tokenSpan } from './shared';

const TOKEN = /"(?:[^"\\]|\\[\s\S])*"|'(?:[^'\\]|\\[\s\S])*'|\S+/g;
const INTEGER = /^-?\d+(?:\.\d+)?$/;

/** Highlight Redis commands and return escaped HTML. */
export function highlightRedis(code: string): string {
  TOKEN.lastIndex = 0;

  let html = '';
  let lastIndex = 0;
  let expectsCommand = true;

  for (let match = TOKEN.exec(code); match !== null; match = TOKEN.exec(code)) {
    const gap = code.slice(lastIndex, match.index);
    html += escapeHtml(gap);
    if (gap.includes('\n')) expectsCommand = true;

    const token = match[0];

    if (expectsCommand) {
      html += tokenSpan('syntax-command', token);
      expectsCommand = false;
    } else if (token.startsWith('"') || token.startsWith("'")) {
      html += tokenSpan('syntax-string', token);
    } else if (INTEGER.test(token)) {
      html += tokenSpan('syntax-number', token);
    } else {
      html += escapeHtml(token);
    }

    lastIndex = match.index + token.length;
  }

  return html + escapeHtml(code.slice(lastIndex));
}
