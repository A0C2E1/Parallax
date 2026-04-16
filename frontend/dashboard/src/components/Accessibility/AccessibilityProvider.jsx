/**
 * AccessibilityProvider — context provider managing accessibility state.
 *
 * Detects OS preferences (reduced motion, high contrast), manages font size,
 * provides screen reader live regions, and auto-switches themes for
 * prefers-contrast: more.
 */

import { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';

const AccessibilityContext = createContext({
  prefersReducedMotion: false,
  prefersHighContrast: false,
  fontSize: 'medium',
  setFontSize: () => {},
  announce: () => {},
  announceAssertive: () => {},
});

export function useAccessibility() {
  return useContext(AccessibilityContext);
}

function useMediaQuery(query) {
  const [matches, setMatches] = useState(() => {
    if (typeof window === 'undefined') return false;
    return window.matchMedia(query).matches;
  });

  useEffect(() => {
    const mql = window.matchMedia(query);
    const handler = (e) => setMatches(e.matches);
    mql.addEventListener('change', handler);
    return () => mql.removeEventListener('change', handler);
  }, [query]);

  return matches;
}

export default function AccessibilityProvider({ children }) {
  const prefersReducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)');
  const prefersHighContrast = useMediaQuery('(prefers-contrast: more)');

  const [fontSize, setFontSize] = useState(() => {
    return localStorage.getItem('orbital-font-size') || 'medium';
  });

  // Live region refs for screen reader announcements
  const politeRef = useRef(null);
  const assertiveRef = useRef(null);

  // Apply reduced motion class
  useEffect(() => {
    const root = document.documentElement;
    if (prefersReducedMotion) {
      root.classList.add('reduce-motion');
    } else {
      root.classList.remove('reduce-motion');
    }
  }, [prefersReducedMotion]);

  // Auto-switch to high contrast theme if OS preference detected
  useEffect(() => {
    if (prefersHighContrast) {
      const stored = localStorage.getItem('orbital-theme');
      if (stored !== 'high-contrast') {
        // Dispatch event for useTheme to pick up
        window.dispatchEvent(new CustomEvent('orbital:theme-auto', { detail: 'high-contrast' }));
      }
    }
  }, [prefersHighContrast]);

  // Apply font size class
  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove('font-small', 'font-medium', 'font-large');
    root.classList.add(`font-${fontSize}`);
    localStorage.setItem('orbital-font-size', fontSize);
  }, [fontSize]);

  // Screen reader announcement (polite)
  const announce = useCallback((message) => {
    if (politeRef.current) {
      politeRef.current.textContent = '';
      // Force reflow so screen reader re-reads
      requestAnimationFrame(() => {
        if (politeRef.current) politeRef.current.textContent = message;
      });
    }
  }, []);

  // Screen reader announcement (assertive — interrupts)
  const announceAssertive = useCallback((message) => {
    if (assertiveRef.current) {
      assertiveRef.current.textContent = '';
      requestAnimationFrame(() => {
        if (assertiveRef.current) assertiveRef.current.textContent = message;
      });
    }
  }, []);

  return (
    <AccessibilityContext.Provider
      value={{
        prefersReducedMotion,
        prefersHighContrast,
        fontSize,
        setFontSize,
        announce,
        announceAssertive,
      }}
    >
      {children}

      {/* Live regions for screen reader announcements */}
      <div
        ref={politeRef}
        role="status"
        aria-live="polite"
        aria-atomic="true"
        className="sr-only"
      />
      <div
        ref={assertiveRef}
        role="alert"
        aria-live="assertive"
        aria-atomic="true"
        className="sr-only"
      />
    </AccessibilityContext.Provider>
  );
}
