/** Helpers shared by the decorative line-number gutters. */

/** Number of lines in `text`; a trailing newline starts a final empty line. */
export function countLines(text: string): number {
  return text.split('\n').length;
}

const GUTTER_LEFT = 12;
const GUTTER_RIGHT = 10;
/** JetBrains Mono digits measure 7.5px at the editor's 12.5px size. */
const DIGIT_WIDTH = 7.5;
const MIN_GUTTER_WIDTH = 34;

/** Width of a right-aligned line-number gutter for `lineCount` lines. */
export function lineGutterWidth(lineCount: number): number {
  const digits = String(Math.max(lineCount, 1)).length;
  return Math.max(
    MIN_GUTTER_WIDTH,
    Math.ceil(GUTTER_LEFT + digits * DIGIT_WIDTH + GUTTER_RIGHT),
  );
}

/** `1\n2\n...` so a gutter can render every number with white-space: pre. */
export function lineNumbersText(lineCount: number): string {
  const count = Math.max(lineCount, 0);
  return Array.from({ length: count }, (_, index) => index + 1).join('\n');
}
