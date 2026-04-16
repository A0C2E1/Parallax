/**
 * SavedViews — dropdown panel for managing bookmarked map views.
 *
 * Access: click "Views" button in top bar, or Ctrl+S to save current view.
 * Lists default + user-created views with restore, rename, and delete.
 *
 * Keyboard: Ctrl+1..5 restores the first 5 views.
 */

import { useState, useEffect, useRef } from 'react';
import { Bookmark, Plus, ChevronDown } from 'lucide-react';
import useSavedViews from '../../hooks/useSavedViews';
import ViewCard from './ViewCard';
import './saved-views.css';

export default function SavedViews() {
  const { views, saveView, restoreView, deleteView, renameView, restoreByIndex } = useSavedViews();
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [newName, setNewName] = useState('');
  const panelRef = useRef(null);

  // Close on click outside
  useEffect(() => {
    if (!open) return;
    const handler = (e) => {
      if (panelRef.current && !panelRef.current.contains(e.target)) {
        setOpen(false);
        setSaving(false);
      }
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [open]);

  // Close on Escape
  useEffect(() => {
    if (!open) return;
    const handler = (e) => {
      if (e.key === 'Escape') {
        setOpen(false);
        setSaving(false);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [open]);

  // Ctrl+S to save, Ctrl+1..5 to restore
  useEffect(() => {
    const handler = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault();
        setOpen(true);
        setSaving(true);
      }
      if ((e.ctrlKey || e.metaKey) && e.key >= '1' && e.key <= '5') {
        e.preventDefault();
        restoreByIndex(parseInt(e.key, 10) - 1);
      }
    };
    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, [restoreByIndex]);

  const handleSave = () => {
    const name = newName.trim() || `View ${views.length + 1}`;
    saveView(name);
    setNewName('');
    setSaving(false);
  };

  const handleRestore = (viewId) => {
    restoreView(viewId);
    setOpen(false);
  };

  return (
    <div className="saved-views" ref={panelRef}>
      {/* Trigger button */}
      <button
        className="saved-views__trigger"
        onClick={() => setOpen((o) => !o)}
        title="Saved views (Ctrl+S to save)"
      >
        <Bookmark size={13} />
        <span className="saved-views__label">Views</span>
        <ChevronDown size={10} />
      </button>

      {/* Dropdown panel */}
      {open && (
        <div className="saved-views__panel">
          <div className="saved-views__header">
            <span className="saved-views__title">Saved Views</span>
            <button
              className="saved-views__save-btn"
              onClick={() => setSaving(true)}
              title="Save current view"
            >
              <Plus size={12} />
              <span>Save</span>
            </button>
          </div>

          {/* Save new view form */}
          {saving && (
            <div className="saved-views__save-form">
              <input
                className="saved-views__input"
                placeholder="View name..."
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleSave();
                  if (e.key === 'Escape') setSaving(false);
                }}
                autoFocus
              />
              <button className="saved-views__confirm" onClick={handleSave}>
                Save
              </button>
            </div>
          )}

          {/* View list */}
          <div className="saved-views__list">
            {views.map((view, i) => (
              <ViewCard
                key={view.id}
                view={view}
                onRestore={handleRestore}
                onDelete={deleteView}
                onRename={renameView}
              />
            ))}
          </div>

          {/* Hint */}
          <div className="saved-views__hint">
            Ctrl+1..5 to quick-restore · Ctrl+S to save
          </div>
        </div>
      )}
    </div>
  );
}
