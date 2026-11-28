import { describe, expect, it } from 'vitest';
import { countLines, lineGutterWidth, lineNumbersText } from '../src/lib/lines';

describe('countLines', () => {
  it('counts a trailing newline as a final empty line', () => {
    expect(countLines('')).toBe(1);
    expect(countLines('one')).toBe(1);
    expect(countLines('one\ntwo')).toBe(2);
    expect(countLines('one\ntwo\n')).toBe(3);
  });
});

describe('lineGutterWidth', () => {
  it('keeps a minimum width for short files', () => {
    expect(lineGutterWidth(1)).toBe(34);
    expect(lineGutterWidth(9)).toBe(34);
  });

  it('widens with each extra digit', () => {
    expect(lineGutterWidth(40)).toBe(37);
    expect(lineGutterWidth(123)).toBe(45);
    expect(lineGutterWidth(1234)).toBe(52);
  });

  it('treats an empty or invalid count as one line', () => {
    expect(lineGutterWidth(0)).toBe(34);
    expect(lineGutterWidth(-5)).toBe(34);
  });
});

describe('lineNumbersText', () => {
  it('renders one number per line', () => {
    expect(lineNumbersText(1)).toBe('1');
    expect(lineNumbersText(3)).toBe('1\n2\n3');
    expect(lineNumbersText(0)).toBe('');
  });
});
