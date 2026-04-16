/**
 * Theme definitions — three presets for different environments.
 *
 * Each theme provides CSS custom property values and a MapLibre GL base style URL.
 * Themes are applied by setting CSS variables on document.documentElement.
 */

export const themes = {
  darkOps: {
    id: 'dark-ops',
    label: 'Dark Ops',
    description: 'Default dark theme for low-light environments',
    mapStyle: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
    vars: {
      '--bg-primary': '#0a0e17',
      '--bg-secondary': '#111827',
      '--bg-tertiary': '#1a2332',
      '--bg-panel': '#0d1320',
      '--border': '#1e2d3d',
      '--border-active': '#2563eb',
      '--text-primary': '#e2e8f0',
      '--text-secondary': '#94a3b8',
      '--text-muted': '#64748b',
      '--accent-blue': '#3b82f6',
      '--accent-cyan': '#06b6d4',
      '--alert-flash': '#ef4444',
      '--alert-priority': '#f59e0b',
      '--alert-routine': '#3b82f6',
      '--score-high': '#22c55e',
      '--score-medium': '#f59e0b',
      '--score-low': '#ef4444',
    },
  },

  lightTactical: {
    id: 'light-tactical',
    label: 'Light Tactical',
    description: 'Light theme for bright environments and printing',
    mapStyle: 'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json',
    vars: {
      '--bg-primary': '#f8fafc',
      '--bg-secondary': '#f1f5f9',
      '--bg-tertiary': '#e2e8f0',
      '--bg-panel': '#ffffff',
      '--border': '#cbd5e1',
      '--border-active': '#2563eb',
      '--text-primary': '#0f172a',
      '--text-secondary': '#475569',
      '--text-muted': '#94a3b8',
      '--accent-blue': '#2563eb',
      '--accent-cyan': '#0891b2',
      '--alert-flash': '#dc2626',
      '--alert-priority': '#d97706',
      '--alert-routine': '#2563eb',
      '--score-high': '#16a34a',
      '--score-medium': '#d97706',
      '--score-low': '#dc2626',
    },
  },

  highContrast: {
    id: 'high-contrast',
    label: 'High Contrast',
    description: 'Maximum contrast for accessibility',
    mapStyle: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
    vars: {
      '--bg-primary': '#000000',
      '--bg-secondary': '#0a0a0a',
      '--bg-tertiary': '#1a1a1a',
      '--bg-panel': '#000000',
      '--border': '#ffffff',
      '--border-active': '#00ffff',
      '--text-primary': '#ffffff',
      '--text-secondary': '#e0e0e0',
      '--text-muted': '#b0b0b0',
      '--accent-blue': '#00aaff',
      '--accent-cyan': '#00ffff',
      '--alert-flash': '#ff0000',
      '--alert-priority': '#ffff00',
      '--alert-routine': '#00aaff',
      '--score-high': '#00ff00',
      '--score-medium': '#ffff00',
      '--score-low': '#ff0000',
    },
  },
};

/** Look up a theme object by its string ID. */
export function getThemeById(id) {
  for (const theme of Object.values(themes)) {
    if (theme.id === id) return theme;
  }
  return themes.darkOps;
}
