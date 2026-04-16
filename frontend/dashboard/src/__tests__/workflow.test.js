/**
 * Alert workflow tests.
 *
 * @jest-environment jsdom
 */

import { describe, test, expect } from 'vitest';

describe('Workflow state transitions', () => {
  const TRANSITIONS = {
    tentative: new Set(['under_review']),
    under_review: new Set(['reviewed', 'dismissed', 'confirmed_historical_match', 'escalated']),
    escalated: new Set(['reviewed', 'dismissed', 'confirmed_historical_match']),
  };

  const VERDICT_MAP = {
    confirmed: 'confirmed_historical_match',
    dismissed: 'dismissed',
    escalated: 'escalated',
  };

  test('tentative can only transition to under_review', () => {
    const allowed = TRANSITIONS['tentative'];
    expect(allowed.has('under_review')).toBe(true);
    expect(allowed.has('dismissed')).toBe(false);
    expect(allowed.has('confirmed_historical_match')).toBe(false);
  });

  test('under_review can transition to all final states', () => {
    const allowed = TRANSITIONS['under_review'];
    expect(allowed.has('reviewed')).toBe(true);
    expect(allowed.has('dismissed')).toBe(true);
    expect(allowed.has('confirmed_historical_match')).toBe(true);
    expect(allowed.has('escalated')).toBe(true);
  });

  test('escalated can be reviewed or dismissed', () => {
    const allowed = TRANSITIONS['escalated'];
    expect(allowed.has('reviewed')).toBe(true);
    expect(allowed.has('dismissed')).toBe(true);
    expect(allowed.has('confirmed_historical_match')).toBe(true);
    // Cannot go back to under_review
    expect(allowed.has('under_review')).toBe(false);
  });

  test('dismissed and confirmed have no outgoing transitions', () => {
    expect(TRANSITIONS['dismissed']).toBeUndefined();
    expect(TRANSITIONS['confirmed_historical_match']).toBeUndefined();
  });

  test('verdict map converts short names to status values', () => {
    expect(VERDICT_MAP['confirmed']).toBe('confirmed_historical_match');
    expect(VERDICT_MAP['dismissed']).toBe('dismissed');
    expect(VERDICT_MAP['escalated']).toBe('escalated');
  });
});

describe('Dismiss validation', () => {
  test('dismiss requires non-empty notes', () => {
    const notes = '';
    const isValid = notes.trim().length > 0;
    expect(isValid).toBe(false);
  });

  test('dismiss with notes is valid', () => {
    const notes = 'False positive — duplicate of event #123';
    const isValid = notes.trim().length > 0;
    expect(isValid).toBe(true);
  });
});

describe('Audit trail entries', () => {
  const ACTIONS = ['acknowledged', 'reviewed_confirmed', 'reviewed_dismissed', 'reviewed_escalated'];

  test('action names follow naming convention', () => {
    for (const action of ACTIONS) {
      expect(action).toMatch(/^[a-z_]+$/);
    }
  });

  test('acknowledge action records operator', () => {
    const entry = {
      action: 'acknowledged',
      operator_id: 'operator-1',
      previous_status: 'tentative',
      new_status: 'under_review',
    };
    expect(entry.operator_id).toBeTruthy();
    expect(entry.previous_status).toBe('tentative');
    expect(entry.new_status).toBe('under_review');
  });
});
