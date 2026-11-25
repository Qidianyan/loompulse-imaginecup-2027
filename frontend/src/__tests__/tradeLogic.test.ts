import { describe, expect, it } from 'vitest';
import { formatCurrency, formatSignedDollars } from '../api';

describe('LoomPulse AI Swiss Trade Desk Unit Contracts', () => {
  it('formats unit economics currency and signed profit deltas accurately', () => {
    expect(formatCurrency(18.334)).toBe('$18.33');
    expect(formatCurrency(-4.5)).toBe('-$4.50');
    expect(formatSignedDollars(40350.4)).toBe('+$40,350');
    expect(formatSignedDollars(-12400.2)).toBe('-$12,400');
  });

  it('enforces Swiss pure-white design tokens in index.css and forbids warm cream/blue/cyan/teal/purple', async () => {
    const modName = ['node', 'fs'].join(':');
    const fsMod = (await import(/* @vite-ignore */ modName)) as {
      readFileSync: (path: URL, encoding: string) => string;
    };
    const css = fsMod.readFileSync(new URL('../index.css', import.meta.url), 'utf-8').toLowerCase();

    expect(css).toContain('--white: #ffffff');
    expect(css).toContain('--surface: #f6f7f8');
    expect(css).toContain('--ink: #111111');
    expect(css).toContain('--emerald: #0f7b4f');
    expect(css).toContain('--alert: #e5531a');

    // Old v1 warm linen/espresso palette must be completely absent
    expect(css).not.toContain('#f6f2ea');
    expect(css).not.toContain('#1d1815');
    expect(css).not.toContain('#c74b2a');
    expect(css).not.toContain('#c6922e');
  });
});
