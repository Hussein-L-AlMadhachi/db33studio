/**
 * Text a Ctrl/Cmd+Enter should execute: the current selection when it holds
 * anything but whitespace, otherwise the whole buffer. A selection made
 * backwards (start after end) is normalised, and a whitespace-only selection
 * falls back to the buffer instead of sending an empty query.
 */
export function runTarget(value: string, selectionStart: number, selectionEnd: number): string {
  const start = Math.min(selectionStart, selectionEnd);
  const end = Math.max(selectionStart, selectionEnd);
  if (start === end) return value;

  const selection = value.slice(start, end);
  return selection.trim() === '' ? value : selection;
}
