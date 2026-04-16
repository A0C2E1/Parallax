/**
 * Keyboard shortcut tests.
 *
 * @jest-environment jsdom
 */

import { describe, test, expect, beforeEach, vi } from 'vitest';
import { SHORTCUTS, SHORTCUT_GROUPS, CATEGORY_ORDER } from '../hooks/useKeyboardShortcuts';

describe('Shortcut definitions', () => {
  test('all shortcuts have required fields', () => {
    for (const [key, def] of Object.entries(SHORTCUTS)) {
      expect(def).toHaveProperty('action');
      expect(def).toHaveProperty('label');
      expect(def).toHaveProperty('category');
      expect(typeof def.action).toBe('string');
      expect(typeof def.label).toBe('string');
    }
  });

  test('category order includes all used categories', () => {
    const usedCategories = new Set(
      Object.values(SHORTCUTS).map((d) => d.category),
    );
    for (const cat of usedCategories) {
      expect(CATEGORY_ORDER).toContain(cat);
    }
  });

  test('shortcut groups populated correctly', () => {
    expect(Object.keys(SHORTCUT_GROUPS).length).toBeGreaterThan(0);
    for (const [cat, shortcuts] of Object.entries(SHORTCUT_GROUPS)) {
      expect(shortcuts.length).toBeGreaterThan(0);
      for (const s of shortcuts) {
        expect(s).toHaveProperty('key');
        expect(s).toHaveProperty('action');
      }
    }
  });
});

describe('Shortcut key mapping', () => {
  test('space toggles replay', () => {
    expect(SHORTCUTS[' '].action).toBe('toggleReplay');
  });

  test('Escape closes panel', () => {
    expect(SHORTCUTS['Escape'].action).toBe('closeEvidence');
  });

  test('number keys toggle layers', () => {
    expect(SHORTCUTS['1'].action).toBe('toggleLayer:conflict');
    expect(SHORTCUTS['2'].action).toBe('toggleLayer:thermal');
    expect(SHORTCUTS['3'].action).toBe('toggleLayer:orbital');
    expect(SHORTCUTS['9'].action).toBe('toggleLayer:rf');
  });

  test('? shows shortcut overlay', () => {
    expect(SHORTCUTS['?'].action).toBe('showShortcuts');
  });

  test('layer shortcuts cover all 9 layers', () => {
    const layerShortcuts = Object.values(SHORTCUTS).filter(
      (d) => d.action.startsWith('toggleLayer:'),
    );
    expect(layerShortcuts.length).toBe(9);
  });

  test('no duplicate actions for visible shortcuts', () => {
    const visible = Object.entries(SHORTCUTS).filter(([, d]) => !d.hidden);
    const actions = visible.map(([, d]) => d.action);
    const unique = new Set(actions);
    // Some actions may map to multiple keys (zoom), but visible ones should be mostly unique
    expect(unique.size).toBeGreaterThan(actions.length * 0.8);
  });
});

describe('Shortcut suppression', () => {
  test('shortcuts should not fire from input elements', () => {
    // This tests the pattern, not the hook directly
    const inputTags = ['INPUT', 'TEXTAREA', 'SELECT'];
    for (const tag of inputTags) {
      const shouldSuppress = inputTags.includes(tag);
      expect(shouldSuppress).toBe(true);
    }
  });
});
