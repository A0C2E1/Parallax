/**
 * FocusTrap — traps keyboard focus within a modal/overlay.
 *
 * When mounted, focuses the first focusable element. Tab/Shift+Tab cycle
 * through focusable children. Restores focus to the trigger element on unmount.
 */

import { useEffect, useRef } from 'react';

const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(', ');

export default function FocusTrap({ children, active = true }) {
  const containerRef = useRef(null);
  const previousFocusRef = useRef(null);

  useEffect(() => {
    if (!active) return;

    // Store the element that was focused before the trap opened
    previousFocusRef.current = document.activeElement;

    // Focus first focusable element
    const container = containerRef.current;
    if (container) {
      const first = container.querySelector(FOCUSABLE);
      if (first) first.focus();
    }

    // Restore focus on unmount
    return () => {
      if (previousFocusRef.current && typeof previousFocusRef.current.focus === 'function') {
        previousFocusRef.current.focus();
      }
    };
  }, [active]);

  // Trap Tab key within the container
  useEffect(() => {
    if (!active) return;

    const handler = (e) => {
      if (e.key !== 'Tab') return;

      const container = containerRef.current;
      if (!container) return;

      const focusable = Array.from(container.querySelectorAll(FOCUSABLE));
      if (focusable.length === 0) return;

      const first = focusable[0];
      const last = focusable[focusable.length - 1];

      if (e.shiftKey) {
        if (document.activeElement === first) {
          e.preventDefault();
          last.focus();
        }
      } else {
        if (document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, [active]);

  return (
    <div ref={containerRef}>
      {children}
    </div>
  );
}
