/**
 * mapColors — reads CSS variable values for MapLibre GL paint properties.
 *
 * MapLibre GL JS cannot read CSS custom properties directly in paint/layout
 * expressions. This helper reads the computed values from the document root
 * and returns them as plain hex strings for use in addLayer() paint objects.
 *
 * Call getMapColors() after any theme change to get updated values.
 */

const VAR_KEYS = [
  '--alert-flash',
  '--alert-priority',
  '--alert-routine',
  '--score-high',
  '--score-medium',
  '--score-low',
  '--accent-cyan',
  '--accent-blue',
  '--bg-primary',
  '--border',
  '--text-primary',
  '--text-muted',
];

/**
 * Read current CSS variable values from the document root.
 * @returns {Object} Map of camelCase names to hex color strings.
 */
export function getMapColors() {
  const root = getComputedStyle(document.documentElement);
  return {
    flash: root.getPropertyValue('--alert-flash').trim(),
    priority: root.getPropertyValue('--alert-priority').trim(),
    routine: root.getPropertyValue('--alert-routine').trim(),
    scoreHigh: root.getPropertyValue('--score-high').trim(),
    scoreMedium: root.getPropertyValue('--score-medium').trim(),
    scoreLow: root.getPropertyValue('--score-low').trim(),
    accentCyan: root.getPropertyValue('--accent-cyan').trim(),
    accentBlue: root.getPropertyValue('--accent-blue').trim(),
    bgPrimary: root.getPropertyValue('--bg-primary').trim(),
    border: root.getPropertyValue('--border').trim(),
    textPrimary: root.getPropertyValue('--text-primary').trim(),
    textMuted: root.getPropertyValue('--text-muted').trim(),
  };
}

/**
 * Read all CSS variables as a raw key→value map.
 * @returns {Object} Map of CSS variable names to values.
 */
export function getAllCSSVars() {
  const root = getComputedStyle(document.documentElement);
  const result = {};
  for (const key of VAR_KEYS) {
    result[key] = root.getPropertyValue(key).trim();
  }
  return result;
}
