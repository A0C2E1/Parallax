/**
 * ShortcutOverlay — modal showing all keyboard shortcuts grouped by category.
 *
 * Triggered by pressing '?'. Closes on Escape or clicking the backdrop.
 * Two-column grid layout with keyboard key badges.
 */

import { useEffect } from 'react';
import { X, Keyboard } from 'lucide-react';
import { SHORTCUT_GROUPS, CATEGORY_ORDER } from '../../hooks/useKeyboardShortcuts';
import '../../styles/shortcuts.css';

/** Map special key names to display labels. */
const KEY_DISPLAY = {
  ' ': 'Space',
  'Escape': 'Esc',
  'ArrowRight': '\u2192',
  'ArrowLeft': '\u2190',
  'ArrowUp': '\u2191',
  'ArrowDown': '\u2193',
};

export default function ShortcutOverlay({ onClose }) {
  // Close on Escape
  useEffect(() => {
    const h = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [onClose]);

  return (
    <div className="shortcut-overlay" onClick={onClose}>
      <div className="shortcut-modal" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="shortcut-modal__header">
          <span className="shortcut-modal__title">
            <Keyboard size={14} style={{ marginRight: 6, verticalAlign: 'middle' }} />
            Keyboard Shortcuts
          </span>
          <button className="shortcut-modal__close" onClick={onClose}>
            <X size={14} />
          </button>
        </div>

        {/* Body — two-column grid of categories */}
        <div className="shortcut-modal__body">
          {CATEGORY_ORDER.map((category) => {
            const shortcuts = SHORTCUT_GROUPS[category];
            if (!shortcuts || shortcuts.length === 0) return null;

            return (
              <div key={category} className="shortcut-category">
                <div className="shortcut-category__title">{category}</div>
                {shortcuts.map((shortcut) => (
                  <ShortcutRow
                    key={shortcut.key}
                    keyName={shortcut.key}
                    label={shortcut.label}
                  />
                ))}
              </div>
            );
          })}
        </div>

        {/* Hint */}
        <div className="shortcut-modal__hint">
          Press <KeyBadge name="?" /> to toggle this overlay
        </div>
      </div>
    </div>
  );
}

function ShortcutRow({ keyName, label }) {
  // Handle modifier+key combos (e.g. "Ctrl+s")
  const parts = keyName.split('+');

  return (
    <div className="shortcut-row">
      <div className="shortcut-row__keys">
        {parts.map((part, i) => (
          <KeyBadge key={i} name={part} />
        ))}
      </div>
      <span className="shortcut-row__label">{label}</span>
    </div>
  );
}

function KeyBadge({ name }) {
  const display = KEY_DISPLAY[name] || name;
  const isWide = display.length > 2;

  return (
    <span className={`shortcut-key ${isWide ? 'shortcut-key--wide' : ''}`}>
      {display}
    </span>
  );
}
