/**
 * ViewCard — individual saved view with metadata and action buttons.
 *
 * Shows: name, timestamp, active layer count, and restore/delete controls.
 * Built-in views have a lock indicator and cannot be deleted.
 */

import { useState } from 'react';
import { MapPin, Trash2, Edit2, Lock, Check, X } from 'lucide-react';
import clsx from 'clsx';

export default function ViewCard({ view, isActive, onRestore, onDelete, onRename }) {
  const [editing, setEditing] = useState(false);
  const [editName, setEditName] = useState(view.name);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const activeLayers = Object.values(view.layers || {}).filter(Boolean).length;
  const savedDate = view.savedAt
    ? new Date(view.savedAt).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
    : '';
  const zoom = view.mapState?.zoom?.toFixed(0) || '?';

  const handleSaveRename = () => {
    if (editName.trim() && editName !== view.name) {
      onRename(view.id, editName.trim());
    }
    setEditing(false);
  };

  const handleDelete = () => {
    if (confirmDelete) {
      onDelete(view.id);
      setConfirmDelete(false);
    } else {
      setConfirmDelete(true);
      setTimeout(() => setConfirmDelete(false), 3000);
    }
  };

  return (
    <div className={clsx('view-card', isActive && 'view-card--active')}>
      {/* Left: restore on click */}
      <button className="view-card__main" onClick={() => onRestore(view.id)}>
        <div className="view-card__icon">
          <MapPin size={14} />
        </div>
        <div className="view-card__info">
          {editing ? (
            <div className="view-card__edit-row" onClick={(e) => e.stopPropagation()}>
              <input
                className="view-card__edit-input"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleSaveRename();
                  if (e.key === 'Escape') setEditing(false);
                }}
                autoFocus
              />
              <button className="view-card__edit-btn" onClick={handleSaveRename}>
                <Check size={12} />
              </button>
              <button className="view-card__edit-btn" onClick={() => setEditing(false)}>
                <X size={12} />
              </button>
            </div>
          ) : (
            <span className="view-card__name">{view.name}</span>
          )}
          <span className="view-card__meta">
            z{zoom} · {activeLayers} layers · {savedDate}
          </span>
        </div>
      </button>

      {/* Right: actions */}
      <div className="view-card__actions">
        {view.builtIn ? (
          <span className="view-card__lock" title="Built-in view">
            <Lock size={12} />
          </span>
        ) : (
          <>
            <button
              className="view-card__action-btn"
              onClick={(e) => { e.stopPropagation(); setEditing(true); }}
              title="Rename"
            >
              <Edit2 size={12} />
            </button>
            <button
              className={clsx('view-card__action-btn', confirmDelete && 'view-card__action-btn--danger')}
              onClick={(e) => { e.stopPropagation(); handleDelete(); }}
              title={confirmDelete ? 'Click again to confirm' : 'Delete'}
            >
              <Trash2 size={12} />
            </button>
          </>
        )}
      </div>
    </div>
  );
}
