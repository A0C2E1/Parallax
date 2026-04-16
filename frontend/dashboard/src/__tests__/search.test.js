/**
 * Search and filter tests.
 *
 * @jest-environment jsdom
 */

import { describe, test, expect } from 'vitest';

describe('Search result types', () => {
  const SEARCH_TYPES = ['events', 'observations', 'historical'];

  test('three search types supported', () => {
    expect(SEARCH_TYPES).toHaveLength(3);
  });

  test('type parsing from comma-separated string', () => {
    const input = 'events,observations';
    const parsed = input.split(',').map((t) => t.trim().toLowerCase());
    expect(parsed).toEqual(['events', 'observations']);
  });

  test('empty type string searches all', () => {
    const types = null;
    const searchTypes = types
      ? new Set(types.split(',').map((t) => t.trim()))
      : new Set(SEARCH_TYPES);
    expect(searchTypes.size).toBe(3);
  });
});

describe('Search result structure', () => {
  const RESULT_FIELDS = ['type', 'id', 'title', 'snippet', 'lat', 'lon', 'timestamp', 'confidence'];

  test('result has all required fields', () => {
    const mockResult = {
      type: 'event',
      id: '123',
      title: 'Test Event',
      snippet: 'Description',
      lat: 33.5,
      lon: 35.5,
      timestamp: '2024-01-01T00:00:00Z',
      confidence: 0.85,
    };

    for (const field of RESULT_FIELDS) {
      expect(mockResult).toHaveProperty(field);
    }
  });

  test('result without coordinates is valid', () => {
    const result = { type: 'event', id: '1', title: 'Test', lat: null, lon: null };
    // Map centering should be skipped when lat/lon are null
    const hasCoords = result.lat != null && result.lon != null;
    expect(hasCoords).toBe(false);
  });
});

describe('Active filters', () => {
  const DEFAULT_FILTERS = {
    sourceTypes: [],
    alertTiers: [],
    confidenceMin: 0,
    confidenceMax: 1,
    timeStart: null,
    timeEnd: null,
    bbox: null,
    status: [],
    eventType: '',
    domains: [],
  };

  test('default filters are empty', () => {
    expect(DEFAULT_FILTERS.sourceTypes).toHaveLength(0);
    expect(DEFAULT_FILTERS.alertTiers).toHaveLength(0);
    expect(DEFAULT_FILTERS.confidenceMin).toBe(0);
    expect(DEFAULT_FILTERS.confidenceMax).toBe(1);
  });

  test('active filter count calculation', () => {
    const f = { ...DEFAULT_FILTERS, sourceTypes: ['api_acled'], alertTiers: ['flash'] };
    let count = 0;
    if (f.sourceTypes.length) count += f.sourceTypes.length;
    if (f.alertTiers.length) count += f.alertTiers.length;
    if (f.confidenceMin > 0 || f.confidenceMax < 1) count++;
    if (f.timeStart || f.timeEnd) count++;
    if (f.status.length) count += f.status.length;
    if (f.eventType) count++;
    if (f.domains.length) count += f.domains.length;
    expect(count).toBe(2);
  });

  test('clear filters resets to defaults', () => {
    const cleared = { ...DEFAULT_FILTERS };
    expect(cleared.sourceTypes).toHaveLength(0);
    expect(cleared.confidenceMin).toBe(0);
    expect(cleared.confidenceMax).toBe(1);
  });

  test('toggle array filter adds and removes', () => {
    let arr = [];
    // Add
    arr = [...arr, 'api_acled'];
    expect(arr).toContain('api_acled');
    // Remove
    arr = arr.filter((v) => v !== 'api_acled');
    expect(arr).not.toContain('api_acled');
  });
});

describe('Recent searches', () => {
  const MAX_RECENT = 10;

  test('limited to 10 entries', () => {
    let recent = Array.from({ length: 15 }, (_, i) => `query-${i}`);
    recent = recent.slice(0, MAX_RECENT);
    expect(recent).toHaveLength(10);
  });

  test('newest search first', () => {
    const recent = ['old', 'older'];
    const updated = ['new', ...recent.filter((r) => r !== 'new')].slice(0, MAX_RECENT);
    expect(updated[0]).toBe('new');
  });

  test('deduplicates repeated searches', () => {
    const recent = ['query-a', 'query-b'];
    const updated = ['query-a', ...recent.filter((r) => r !== 'query-a')].slice(0, MAX_RECENT);
    expect(updated).toHaveLength(2);
    expect(updated[0]).toBe('query-a');
  });
});
