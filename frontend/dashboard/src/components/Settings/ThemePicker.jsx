/**
 * ThemePicker — visual theme selection with live preview swatches.
 *
 * Shows three theme cards in a row. Each card displays:
 * - 5 color swatches from the theme's CSS variables
 * - Theme label and description
 * - Active indicator (cyan border)
 *
 * Click to switch immediately. Theme persists to localStorage.
 */

import clsx from 'clsx';
import { themes } from '../../themes';
import './theme-picker.css';

/** Swatch keys to display as a color preview strip. */
const SWATCH_VARS = [
  '--bg-primary',
  '--accent-cyan',
  '--alert-flash',
  '--alert-priority',
  '--score-high',
];

export default function ThemePicker({ currentThemeId, onThemeChange }) {
  const themeList = Object.values(themes);

  return (
    <div className="theme-picker">
      <h3 className="theme-picker__heading">Theme</h3>
      <div className="theme-picker__cards">
        {themeList.map((theme) => (
          <button
            key={theme.id}
            className={clsx(
              'theme-card',
              currentThemeId === theme.id && 'theme-card--active',
            )}
            onClick={() => onThemeChange(theme.id)}
            type="button"
          >
            {/* Color swatch strip */}
            <div className="theme-card__swatches">
              {SWATCH_VARS.map((varName) => (
                <span
                  key={varName}
                  className="theme-card__swatch"
                  style={{ background: theme.vars[varName] }}
                />
              ))}
            </div>

            {/* Label + description */}
            <span className="theme-card__label">{theme.label}</span>
            <span className="theme-card__desc">{theme.description}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
