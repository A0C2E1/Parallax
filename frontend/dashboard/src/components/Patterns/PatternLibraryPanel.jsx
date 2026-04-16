/**
 * PatternLibraryPanel — browsable pattern library with filter, sort, and CRUD.
 *
 * Shows all patterns (default + custom) as expandable cards. Supports
 * category filtering, multi-sort, and inline pattern editing via PatternEditor.
 *
 * Fetches from: GET /api/v1/patterns
 */

import { useState, useEffect, useCallback, useMemo, memo } from 'react';
import {
  X, Plus, Search, ChevronDown, ChevronUp, Edit3, Clock,
  Zap, Flame, Radio, Shield, Eye, AlertTriangle, Layers,
  SortAsc, SortDesc,
} from 'lucide-react';
import { formatDistanceToNow } from 'date-fns';
import clsx from 'clsx';
import { fetchJSON } from '../../api/client';
import PatternEditor from './PatternEditor';
import './pattern-library.css';

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const POLL_MS = 60_000;

const CATEGORIES = [
  { id: 'all', label: 'All' },
  { id: 'military', label: 'Military' },
  { id: 'natural_disaster', label: 'Natural Disaster' },
  { id: 'infrastructure', label: 'Infrastructure' },
  { id: 'maritime', label: 'Maritime' },
  { id: 'other', label: 'Other' },
];

const SORT_OPTIONS = [
  { id: 'name', label: 'Name' },
  { id: 'match_count', label: 'Match Count' },
  { id: 'last_matched', label: 'Last Matched' },
];

const DOMAIN_COLORS = {
  conflict: '#ef4444',
  thermal: '#f97316',
  flight: '#06b6d4',
  maritime: '#3b82f6',
  orbital: '#a855f7',
  radiation: '#eab308',
  electronic_warfare: '#ec4899',
  rf_local: '#8b5cf6',
  sdr: '#14b8a6',
};

const CATEGORY_ICONS = {
  military: Zap,
  natural_disaster: Flame,
  infrastructure: Shield,
  maritime: Radio,
  other: Eye,
};

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

function PatternLibraryPanel({ onClose }) {
  const [patterns, setPatterns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(null);
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState('name');
  const [sortAsc, setSortAsc] = useState(true);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingPattern, setEditingPattern] = useState(null);

  // Fetch patterns
  const loadPatterns = useCallback(async () => {
    try {
      const data = await fetchJSON('/patterns');
      const items = Array.isArray(data) ? data : data.patterns || [];
      setPatterns(items);
    } catch (err) {
      console.error('Failed to fetch patterns:', err);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    loadPatterns();
    const id = setInterval(loadPatterns, POLL_MS);
    return () => clearInterval(id);
  }, [loadPatterns]);

  // Close on Escape (only when editor is not open)
  useEffect(() => {
    const handler = (e) => {
      if (e.key === 'Escape' && !editorOpen) onClose();
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose, editorOpen]);

  // Filter & sort
  const filtered = useMemo(() => {
    let result = patterns;

    if (categoryFilter !== 'all') {
      result = result.filter((p) => p.category === categoryFilter);
    }

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      result = result.filter(
        (p) =>
          (p.name || '').toLowerCase().includes(q) ||
          (p.description || '').toLowerCase().includes(q),
      );
    }

    result = [...result].sort((a, b) => {
      let cmp = 0;
      if (sortBy === 'name') {
        cmp = (a.name || '').localeCompare(b.name || '');
      } else if (sortBy === 'match_count') {
        cmp = (a.match_count ?? 0) - (b.match_count ?? 0);
      } else if (sortBy === 'last_matched') {
        const ta = a.last_matched ? new Date(a.last_matched).getTime() : 0;
        const tb = b.last_matched ? new Date(b.last_matched).getTime() : 0;
        cmp = ta - tb;
      }
      return sortAsc ? cmp : -cmp;
    });

    return result;
  }, [patterns, categoryFilter, searchQuery, sortBy, sortAsc]);

  const handleToggleSort = useCallback((field) => {
    if (sortBy === field) {
      setSortAsc((v) => !v);
    } else {
      setSortBy(field);
      setSortAsc(field === 'name');
    }
  }, [sortBy]);

  const handleEdit = useCallback((pattern) => {
    setEditingPattern(pattern);
    setEditorOpen(true);
  }, []);

  const handleCreate = useCallback(() => {
    setEditingPattern(null);
    setEditorOpen(true);
  }, []);

  const handleEditorClose = useCallback(() => {
    setEditorOpen(false);
    setEditingPattern(null);
  }, []);

  const handleSaved = useCallback(() => {
    loadPatterns();
  }, [loadPatterns]);

  return (
    <div className="plib-overlay fade-in" onClick={onClose}>
      <div className="plib-panel slide-in-right" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <header className="plib__header">
          <div className="plib__title">
            <Layers size={14} />
            <span>Pattern Library</span>
            <span className="plib__count">{patterns.length} patterns</span>
          </div>
          <button className="plib__close" onClick={onClose}>
            <X size={14} />
          </button>
        </header>

        {/* Toolbar */}
        <div className="plib__toolbar">
          {/* Search */}
          <div className="plib__search">
            <Search size={12} />
            <input
              className="plib__search-input"
              type="text"
              placeholder="Search patterns…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>

          {/* Category filter pills */}
          <div className="plib__categories">
            {CATEGORIES.map((c) => (
              <button
                key={c.id}
                className={clsx('plib__cat-pill', categoryFilter === c.id && 'plib__cat-pill--active')}
                onClick={() => setCategoryFilter(c.id)}
              >
                {c.label}
              </button>
            ))}
          </div>

          {/* Sort controls */}
          <div className="plib__sort">
            <span className="plib__sort-label">Sort:</span>
            {SORT_OPTIONS.map((s) => (
              <button
                key={s.id}
                className={clsx('plib__sort-btn', sortBy === s.id && 'plib__sort-btn--active')}
                onClick={() => handleToggleSort(s.id)}
              >
                {s.label}
                {sortBy === s.id && (
                  sortAsc ? <SortAsc size={10} /> : <SortDesc size={10} />
                )}
              </button>
            ))}
          </div>
        </div>

        {/* Body */}
        <div className="plib__body">
          {loading && (
            <div className="plib__loading">Loading patterns…</div>
          )}

          {!loading && filtered.length === 0 && (
            <div className="plib__empty">
              No patterns match your filters.
            </div>
          )}

          {filtered.map((p) => {
            const isExpanded = expanded === p.pattern_id;
            const CatIcon = CATEGORY_ICONS[p.category] || AlertTriangle;
            const domainKeys = p.domains ? Object.keys(p.domains) : [];

            return (
              <div
                key={p.pattern_id}
                className={clsx('plib-card', isExpanded && 'plib-card--expanded')}
              >
                {/* Card header */}
                <div
                  className="plib-card__header"
                  onClick={() => setExpanded(isExpanded ? null : p.pattern_id)}
                >
                  <CatIcon size={13} className="plib-card__cat-icon" />

                  <div className="plib-card__info">
                    <span className="plib-card__name">{p.name}</span>
                    <span className={`plib-card__category plib-card__category--${p.category}`}>
                      {p.category?.replace(/_/g, ' ')}
                    </span>
                  </div>

                  {/* Domain dots */}
                  <div className="plib-card__dots">
                    {domainKeys.map((d) => (
                      <span
                        key={d}
                        className="plib-card__dot"
                        style={{ background: DOMAIN_COLORS[d] || '#6b7280' }}
                        title={d}
                      />
                    ))}
                  </div>

                  {/* Match count */}
                  <span className="plib-card__matches">
                    {p.match_count ?? 0}
                  </span>

                  {/* Last matched */}
                  {p.last_matched && (
                    <span className="plib-card__last" title={p.last_matched}>
                      <Clock size={10} />
                      {formatDistanceToNow(new Date(p.last_matched), { addSuffix: true })}
                    </span>
                  )}

                  <span className="plib-card__chevron">
                    {isExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                  </span>
                </div>

                {/* Expanded detail */}
                {isExpanded && (
                  <div className="plib-card__detail">
                    {p.description && (
                      <p className="plib-card__desc">{p.description}</p>
                    )}

                    <div className="plib-card__meta-grid">
                      <MetaItem label="Spatial" value={p.spatial_type || '—'} />
                      <MetaItem label="Radius" value={p.typical_radius_km != null ? `${p.typical_radius_km} km` : '—'} />
                      <MetaItem label="Temporal" value={p.temporal_type || '—'} />
                      <MetaItem label="Duration" value={p.typical_duration_hours != null ? `${p.typical_duration_hours}h` : '—'} />
                      {p.temporal_type === 'periodic' && (
                        <MetaItem label="Period" value={p.period_hours != null ? `${p.period_hours}h` : '—'} />
                      )}
                    </div>

                    {/* Domain weight bars */}
                    {domainKeys.length > 0 && (
                      <div className="plib-card__domain-chart">
                        {domainKeys.map((d) => {
                          const w = p.domains[d] ?? 0;
                          return (
                            <div key={d} className="plib-card__domain-row">
                              <span className="plib-card__domain-label">{d}</span>
                              <div className="plib-card__domain-track">
                                <div
                                  className="plib-card__domain-fill"
                                  style={{
                                    width: `${w * 100}%`,
                                    background: DOMAIN_COLORS[d] || '#6b7280',
                                  }}
                                />
                              </div>
                              <span className="plib-card__domain-val">{w.toFixed(2)}</span>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Thresholds */}
                    {p.thresholds?.length > 0 && (
                      <div className="plib-card__thresholds">
                        <span className="plib-card__thresh-label">Thresholds:</span>
                        {p.thresholds.map((t, i) => (
                          <span key={i} className="plib-card__thresh-pill">
                            {t.key} {t.op} {t.value}
                          </span>
                        ))}
                      </div>
                    )}

                    {/* Type badge */}
                    <div className="plib-card__actions">
                      {p.is_custom === false ? (
                        <span className="plib-card__type-badge plib-card__type-badge--default">
                          Default
                        </span>
                      ) : (
                        <span className="plib-card__type-badge plib-card__type-badge--custom">
                          Custom
                        </span>
                      )}

                      <button
                        className="plib-card__edit-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleEdit(p);
                        }}
                      >
                        <Edit3 size={11} />
                        {p.is_custom === false ? 'View' : 'Edit'}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Create button */}
        <footer className="plib__footer">
          <button className="plib__create-btn" onClick={handleCreate}>
            <Plus size={12} />
            Create Pattern
          </button>
        </footer>
      </div>

      {/* Editor overlay */}
      {editorOpen && (
        <PatternEditor
          pattern={editingPattern}
          onClose={handleEditorClose}
          onSaved={handleSaved}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

function MetaItem({ label, value }) {
  return (
    <div className="plib-card__meta-item">
      <span className="plib-card__meta-key">{label}</span>
      <span className="plib-card__meta-val">{value}</span>
    </div>
  );
}

export default memo(PatternLibraryPanel);
