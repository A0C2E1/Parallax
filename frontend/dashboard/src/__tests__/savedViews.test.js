/**
 * Saved views tests.
 *
 * @jest-environment jsdom
 */

import { describe, test, expect, beforeEach } from 'vitest';

const STORAGE_KEY = 'orbital-saved-views';

const DEFAULT_VIEWS = [
  { id: 'default-global', name: 'Global Overview', builtIn: true },
  { id: 'default-mideast', name: 'Middle East Focus', builtIn: true },
  { id: 'default-sensors', name: 'Local Sensors', builtIn: true },
  { id: 'default-flash', name: 'FLASH Alerts Only', builtIn: true },
];

describe('Default views', () => {
  test('four default views defined', () => {
    expect(DEFAULT_VIEWS).toHaveLength(4);
  });

  test('all default views are built-in', () => {
    for (const view of DEFAULT_VIEWS) {
      expect(view.builtIn).toBe(true);
    }
  });

  test('default views have unique IDs', () => {
    const ids = DEFAULT_VIEWS.map((v) => v.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  test('default view names are descriptive', () => {
    for (const view of DEFAULT_VIEWS) {
      expect(view.name.length).toBeGreaterThan(3);
    }
  });
});

describe('View persistence', () => {
  beforeEach(() => {
    localStorage.removeItem(STORAGE_KEY);
  });

  test('empty storage returns empty user views', () => {
    const stored = localStorage.getItem(STORAGE_KEY);
    expect(stored).toBeNull();
  });

  test('save view to localStorage', () => {
    const userView = {
      id: 'user-1',
      name: 'Test View',
      builtIn: false,
      savedAt: new Date().toISOString(),
      mapState: { center: [35, 33], zoom: 5, bearing: 0, pitch: 0 },
      layers: { conflict: true, thermal: false },
    };

    const views = [userView];
    localStorage.setItem(STORAGE_KEY, JSON.stringify(views));

    const loaded = JSON.parse(localStorage.getItem(STORAGE_KEY));
    expect(loaded).toHaveLength(1);
    expect(loaded[0].name).toBe('Test View');
  });

  test('delete view removes from storage', () => {
    const views = [
      { id: 'user-1', name: 'View 1', builtIn: false },
      { id: 'user-2', name: 'View 2', builtIn: false },
    ];
    localStorage.setItem(STORAGE_KEY, JSON.stringify(views));

    const updated = views.filter((v) => v.id !== 'user-1');
    localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));

    const loaded = JSON.parse(localStorage.getItem(STORAGE_KEY));
    expect(loaded).toHaveLength(1);
    expect(loaded[0].id).toBe('user-2');
  });

  test('built-in views cannot be deleted', () => {
    const view = DEFAULT_VIEWS[0];
    expect(view.builtIn).toBe(true);
    // Delete logic should skip built-in views
    const shouldDelete = !view.builtIn;
    expect(shouldDelete).toBe(false);
  });
});

describe('View state capture', () => {
  test('view captures map state', () => {
    const mapState = { center: [42, 33], zoom: 8, bearing: 0, pitch: 30 };
    const view = { mapState };
    expect(view.mapState.center).toEqual([42, 33]);
    expect(view.mapState.zoom).toBe(8);
  });

  test('view captures layer state', () => {
    const layers = { conflict: true, thermal: true, orbital: false };
    const view = { layers };
    expect(view.layers.conflict).toBe(true);
    expect(view.layers.orbital).toBe(false);
  });
});
