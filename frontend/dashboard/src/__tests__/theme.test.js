/**
 * Theme system tests.
 *
 * @jest-environment jsdom
 */

import { describe, test, expect, beforeEach } from 'vitest';
import { themes, getThemeById } from '../themes';

describe('Theme definitions', () => {
  test('three themes defined', () => {
    expect(Object.keys(themes)).toHaveLength(3);
  });

  test('each theme has required fields', () => {
    for (const theme of Object.values(themes)) {
      expect(theme).toHaveProperty('id');
      expect(theme).toHaveProperty('label');
      expect(theme).toHaveProperty('description');
      expect(theme).toHaveProperty('mapStyle');
      expect(theme).toHaveProperty('vars');
      expect(typeof theme.id).toBe('string');
      expect(typeof theme.mapStyle).toBe('string');
      expect(theme.mapStyle).toMatch(/^https?:\/\//);
    }
  });

  test('dark-ops is default', () => {
    expect(themes.darkOps.id).toBe('dark-ops');
  });

  test('all themes have same CSS variable keys', () => {
    const keys = Object.keys(themes.darkOps.vars).sort();
    for (const theme of Object.values(themes)) {
      expect(Object.keys(theme.vars).sort()).toEqual(keys);
    }
  });

  test('CSS variables start with --', () => {
    for (const theme of Object.values(themes)) {
      for (const key of Object.keys(theme.vars)) {
        expect(key).toMatch(/^--/);
      }
    }
  });

  test('CSS values are valid hex colors', () => {
    const hexPattern = /^#[0-9a-fA-F]{6}$/;
    for (const theme of Object.values(themes)) {
      for (const [key, value] of Object.entries(theme.vars)) {
        expect(value).toMatch(hexPattern);
      }
    }
  });
});

describe('getThemeById', () => {
  test('finds dark-ops', () => {
    const theme = getThemeById('dark-ops');
    expect(theme.id).toBe('dark-ops');
  });

  test('finds light-tactical', () => {
    const theme = getThemeById('light-tactical');
    expect(theme.id).toBe('light-tactical');
  });

  test('finds high-contrast', () => {
    const theme = getThemeById('high-contrast');
    expect(theme.id).toBe('high-contrast');
  });

  test('falls back to dark-ops for unknown id', () => {
    const theme = getThemeById('nonexistent');
    expect(theme.id).toBe('dark-ops');
  });
});

describe('Theme contrast', () => {
  test('dark-ops has dark background', () => {
    const bg = themes.darkOps.vars['--bg-primary'];
    // Dark background should have low luminance
    const r = parseInt(bg.slice(1, 3), 16);
    const g = parseInt(bg.slice(3, 5), 16);
    const b = parseInt(bg.slice(5, 7), 16);
    const luminance = (r + g + b) / 3;
    expect(luminance).toBeLessThan(50);
  });

  test('light-tactical has light background', () => {
    const bg = themes.lightTactical.vars['--bg-primary'];
    const r = parseInt(bg.slice(1, 3), 16);
    const g = parseInt(bg.slice(3, 5), 16);
    const b = parseInt(bg.slice(5, 7), 16);
    const luminance = (r + g + b) / 3;
    expect(luminance).toBeGreaterThan(200);
  });

  test('high-contrast has pure black background', () => {
    expect(themes.highContrast.vars['--bg-primary']).toBe('#000000');
    expect(themes.highContrast.vars['--text-primary']).toBe('#ffffff');
  });
});
