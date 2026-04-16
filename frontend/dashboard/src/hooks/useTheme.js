/**
 * useTheme — manages theme selection, CSS variable application, and persistence.
 *
 * Reads saved theme from localStorage, applies CSS variables to document root,
 * and provides a setter for the theme picker. Also exposes the current
 * MapLibre style URL for map components.
 */

import { useState, useEffect, useCallback } from 'react';
import { themes, getThemeById } from '../themes';

const STORAGE_KEY = 'orbital-theme';

export default function useTheme() {
  const [themeId, setThemeId] = useState(() => {
    return localStorage.getItem(STORAGE_KEY) || 'dark-ops';
  });

  const theme = getThemeById(themeId);

  // Apply CSS variables when theme changes
  useEffect(() => {
    const root = document.documentElement;
    for (const [key, value] of Object.entries(theme.vars)) {
      root.style.setProperty(key, value);
    }

    // Set a data attribute for components that need it
    root.dataset.theme = theme.id;

    // Persist
    localStorage.setItem(STORAGE_KEY, theme.id);
  }, [theme]);

  const setTheme = useCallback((id) => {
    setThemeId(id);
  }, []);

  return {
    theme,
    themeId: theme.id,
    setTheme,
    themes,
    mapStyle: theme.mapStyle,
  };
}
