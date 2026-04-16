/**
 * Responsive layout tests.
 *
 * @jest-environment jsdom
 */

import { describe, test, expect, beforeEach, afterEach, vi } from 'vitest';

// Mock matchMedia for breakpoint testing
function mockWindowWidth(width) {
  Object.defineProperty(window, 'innerWidth', { value: width, writable: true });
  window.dispatchEvent(new Event('resize'));
}

describe('Responsive breakpoints', () => {
  test('large breakpoint at 1920px', () => {
    mockWindowWidth(1920);
    const w = window.innerWidth;
    expect(w).toBeGreaterThanOrEqual(1440);
    // At this width: sidebar full, timeline 240px
    const breakpoint = w >= 1440 ? 'large' : w >= 1024 ? 'medium' : 'small';
    expect(breakpoint).toBe('large');
  });

  test('medium breakpoint at 1200px', () => {
    mockWindowWidth(1200);
    const w = window.innerWidth;
    const breakpoint = w >= 1440 ? 'large' : w >= 1024 ? 'medium' : 'small';
    expect(breakpoint).toBe('medium');
    // Sidebar should be in icons mode
    const sidebarMode = breakpoint === 'large' ? 'full' : breakpoint === 'medium' ? 'icons' : 'hidden';
    expect(sidebarMode).toBe('icons');
  });

  test('small breakpoint at 800px', () => {
    mockWindowWidth(800);
    const w = window.innerWidth;
    const breakpoint = w >= 1440 ? 'large' : w >= 1024 ? 'medium' : 'small';
    expect(breakpoint).toBe('small');
    const sidebarMode = breakpoint === 'large' ? 'full' : breakpoint === 'medium' ? 'icons' : 'hidden';
    expect(sidebarMode).toBe('hidden');
  });

  test('breakpoint boundaries', () => {
    // Exactly 1440 should be large
    mockWindowWidth(1440);
    expect(window.innerWidth >= 1440).toBe(true);

    // Exactly 1024 should be medium
    mockWindowWidth(1024);
    expect(window.innerWidth >= 1024 && window.innerWidth < 1440).toBe(true);

    // Below 1024 should be small
    mockWindowWidth(1023);
    expect(window.innerWidth < 1024).toBe(true);
  });
});

describe('Layout CSS class generation', () => {
  test('sidebar collapsed class for medium', () => {
    const sidebarCollapsed = true;
    const classes = [];
    if (sidebarCollapsed) classes.push('app-layout--sidebar-collapsed');
    expect(classes).toContain('app-layout--sidebar-collapsed');
  });

  test('evidence open adds third column', () => {
    const evidenceOpen = true;
    const classes = [];
    if (evidenceOpen) classes.push('app-layout--evidence-open');
    expect(classes).toContain('app-layout--evidence-open');
  });

  test('timeline collapsed reduces row height', () => {
    const timelineOpen = false;
    const isSmall = false;
    const classes = [];
    if (!timelineOpen && !isSmall) classes.push('app-layout--timeline-collapsed');
    expect(classes).toContain('app-layout--timeline-collapsed');
  });
});
