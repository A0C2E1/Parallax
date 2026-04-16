/**
 * useResponsive — responsive breakpoint detection hook.
 *
 * Tracks window width and provides:
 * - breakpoint: 'large' | 'medium' | 'small'
 * - sidebarMode: 'full' | 'icons' | 'hidden'
 * - Boolean helpers: isLarge, isMedium, isSmall
 */

import { useState, useEffect, useCallback } from 'react';

const BREAKPOINTS = {
  large: 1440,
  medium: 1024,
};

export default function useResponsive() {
  const [state, setState] = useState(() => compute(window.innerWidth));

  const handleResize = useCallback(() => {
    setState(compute(window.innerWidth));
  }, []);

  useEffect(() => {
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [handleResize]);

  return state;
}

function compute(width) {
  if (width >= BREAKPOINTS.large) {
    return {
      breakpoint: 'large',
      sidebarMode: 'full',
      isLarge: true,
      isMedium: false,
      isSmall: false,
      width,
    };
  }
  if (width >= BREAKPOINTS.medium) {
    return {
      breakpoint: 'medium',
      sidebarMode: 'icons',
      isLarge: false,
      isMedium: true,
      isSmall: false,
      width,
    };
  }
  return {
    breakpoint: 'small',
    sidebarMode: 'hidden',
    isLarge: false,
    isMedium: false,
    isSmall: true,
    width,
  };
}
