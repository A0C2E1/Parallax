/**
 * PatternEditor — modal panel for creating and editing event signature patterns.
 *
 * Form sections: basic info, expected domains with weight sliders, spatial and
 * temporal characteristics, signal thresholds, and live preview with test match.
 *
 * Save: POST /api/v1/patterns (new) or PUT /api/v1/patterns/{id} (edit)
 * Test: POST /api/v1/patterns/test
 */

import { useState, useEffect, useCallback, useMemo, memo } from 'react';
import {
  X, Save, Trash2, FlaskConical, ChevronDown, ChevronUp,
  Plus, Minus, AlertTriangle, CheckCircle2, Loader2,
} from 'lucide-react';
import clsx from 'clsx';
import { fetchJSON, postJSON } from '../../api/client';
import PatternMatchBadge from './PatternMatchBadge';
import './pattern-editor.css';

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const CATEGORIES = [
  { id: 'military', label: 'Military' },
  { id: 'natural_disaster', label: 'Natural Disaster' },
  { id: 'infrastructure', label: 'Infrastructure' },
  { id: 'maritime', label: 'Maritime' },
  { id: 'other', label: 'Other' },
];

const DOMAINS = [
  { id: 'conflict', label: 'Conflict', color: '#ef4444' },
  { id: 'thermal', label: 'Thermal', color: '#f97316' },
  { id: 'flight', label: 'Flight', color: '#06b6d4' },
  { id: 'maritime', label: 'Maritime', color: '#3b82f6' },
  { id: 'orbital', label: 'Orbital', color: '#a855f7' },
  { id: 'radiation', label: 'Radiation', color: '#eab308' },
  { id: 'electronic_warfare', label: 'EW', color: '#ec4899' },
  { id: 'rf_local', label: 'RF Local', color: '#8b5cf6' },
  { id: 'sdr', label: 'SDR', color: '#14b8a6' },
];

const SPATIAL_TYPES = [
  { id: 'point', label: 'Point' },
  { id: 'area', label: 'Area' },
  { id: 'linear', label: 'Linear' },
  { id: 'distributed', label: 'Distributed' },
];

const TEMPORAL_TYPES = [
  { id: 'instantaneous', label: 'Instantaneous' },
  { id: 'sustained', label: 'Sustained' },
  { id: 'periodic', label: 'Periodic' },
];

const THRESHOLD_PRESETS = [
  { key: 'frp_mw', op: '>', value: 10, label: 'FRP > 10 MW' },
  { key: 'fatalities', op: '>', value: 1, label: 'Fatalities > 1' },
  { key: 'min_events', op: '>', value: 3, label: 'Min events > 3' },
];

function blankPattern() {
  return {
    name: '',
    description: '',
    category: 'military',
    domains: {},
    spatial_type: 'point',
    typical_radius_km: 10,
    temporal_type: 'instantaneous',
    typical_duration_hours: 1,
    period_hours: 24,
    thresholds: [],
  };
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

function PatternEditor({ pattern, onClose, onSaved }) {
  const isEdit = !!pattern?.pattern_id;

  const [form, setForm] = useState(() => {
    if (pattern) {
      return {
        name: pattern.name || '',
        description: pattern.description || '',
        category: pattern.category || 'military',
        domains: pattern.domains || {},
        spatial_type: pattern.spatial_type || 'point',
        typical_radius_km: pattern.typical_radius_km ?? 10,
        temporal_type: pattern.temporal_type || 'instantaneous',
        typical_duration_hours: pattern.typical_duration_hours ?? 1,
        period_hours: pattern.period_hours ?? 24,
        thresholds: pattern.thresholds || [],
      };
    }
    return blankPattern();
  });

  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResults, setTestResults] = useState(null);
  const [error, setError] = useState(null);
  const [thresholdsOpen, setThresholdsOpen] = useState(
    (pattern?.thresholds?.length ?? 0) > 0,
  );

  // Close on Escape
  useEffect(() => {
    const handler = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose]);

  // Field updaters
  const setField = useCallback((key, value) => {
    setForm((f) => ({ ...f, [key]: value }));
  }, []);

  const toggleDomain = useCallback((domainId) => {
    setForm((f) => {
      const next = { ...f.domains };
      if (next[domainId] != null) {
        delete next[domainId];
      } else {
        next[domainId] = 0.5;
      }
      return { ...f, domains: next };
    });
  }, []);

  const setDomainWeight = useCallback((domainId, weight) => {
    setForm((f) => ({
      ...f,
      domains: { ...f.domains, [domainId]: weight },
    }));
  }, []);

  // Threshold management
  const addThreshold = useCallback((preset) => {
    setForm((f) => ({
      ...f,
      thresholds: [
        ...f.thresholds,
        preset
          ? { key: preset.key, op: preset.op, value: preset.value }
          : { key: '', op: '>', value: 0 },
      ],
    }));
  }, []);

  const updateThreshold = useCallback((index, field, value) => {
    setForm((f) => ({
      ...f,
      thresholds: f.thresholds.map((t, i) =>
        i === index ? { ...t, [field]: value } : t,
      ),
    }));
  }, []);

  const removeThreshold = useCallback((index) => {
    setForm((f) => ({
      ...f,
      thresholds: f.thresholds.filter((_, i) => i !== index),
    }));
  }, []);

  // Build payload
  const buildPayload = useCallback(() => ({
    name: form.name.trim(),
    description: form.description.trim(),
    category: form.category,
    domains: form.domains,
    spatial_type: form.spatial_type,
    typical_radius_km: Number(form.typical_radius_km),
    temporal_type: form.temporal_type,
    typical_duration_hours: Number(form.typical_duration_hours),
    ...(form.temporal_type === 'periodic' && {
      period_hours: Number(form.period_hours),
    }),
    thresholds: form.thresholds.filter((t) => t.key.trim()),
  }), [form]);

  // Validate
  const validation = useMemo(() => {
    const issues = [];
    if (!form.name.trim()) issues.push('Pattern name is required');
    if (Object.keys(form.domains).length === 0) issues.push('Select at least one domain');
    return issues;
  }, [form.name, form.domains]);

  const isValid = validation.length === 0;

  // Save
  const handleSave = useCallback(async () => {
    if (!isValid) return;
    setSaving(true);
    setError(null);
    try {
      const payload = buildPayload();
      if (isEdit) {
        await fetch(`/api/v1/patterns/${pattern.pattern_id}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }).then((r) => {
          if (!r.ok) throw new Error(`API ${r.status}`);
          return r.json();
        });
      } else {
        await postJSON('/patterns', payload);
      }
      onSaved?.();
      onClose();
    } catch (err) {
      setError(err.message);
    }
    setSaving(false);
  }, [isValid, isEdit, pattern, buildPayload, onSaved, onClose]);

  // Delete
  const handleDelete = useCallback(async () => {
    if (!isEdit) return;
    setDeleting(true);
    setError(null);
    try {
      const resp = await fetch(`/api/v1/patterns/${pattern.pattern_id}`, {
        method: 'DELETE',
      });
      if (!resp.ok) throw new Error(`API ${resp.status}`);
      onSaved?.();
      onClose();
    } catch (err) {
      setError(err.message);
    }
    setDeleting(false);
  }, [isEdit, pattern, onSaved, onClose]);

  // Test match
  const handleTest = useCallback(async () => {
    if (!isValid) return;
    setTesting(true);
    setTestResults(null);
    setError(null);
    try {
      const payload = buildPayload();
      const data = await postJSON('/patterns/test', {
        ...payload,
        lookback_hours: 48,
      });
      setTestResults(data);
    } catch (err) {
      setError(err.message);
    }
    setTesting(false);
  }, [isValid, buildPayload]);

  // Max domain weight for bar chart scaling
  const maxWeight = useMemo(() => {
    const vals = Object.values(form.domains);
    return vals.length > 0 ? Math.max(...vals, 0.1) : 1;
  }, [form.domains]);

  return (
    <div className="pe-overlay fade-in" onClick={onClose}>
      <div className="pe-panel slide-in-right" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <header className="pe__header">
          <div className="pe__title">
            <FlaskConical size={14} />
            <span>{isEdit ? 'Edit Pattern' : 'Create Pattern'}</span>
          </div>
          <button className="pe__close" onClick={onClose}>
            <X size={14} />
          </button>
        </header>

        <div className="pe__body">
          {/* ============================================================
           * 1. Basic Info
           * ========================================================== */}
          <Section title="Basic Info">
            <div className="pe__field">
              <label className="pe__label">Pattern Name</label>
              <input
                className="pe__input"
                type="text"
                placeholder="e.g. Missile Strike Pattern"
                value={form.name}
                onChange={(e) => setField('name', e.target.value)}
                maxLength={100}
              />
            </div>

            <div className="pe__field">
              <label className="pe__label">Description</label>
              <textarea
                className="pe__textarea"
                placeholder="Describe the event signature this pattern detects…"
                value={form.description}
                onChange={(e) => setField('description', e.target.value)}
                rows={3}
              />
            </div>

            <div className="pe__field">
              <label className="pe__label">Category</label>
              <select
                className="pe__select"
                value={form.category}
                onChange={(e) => setField('category', e.target.value)}
              >
                {CATEGORIES.map((c) => (
                  <option key={c.id} value={c.id}>{c.label}</option>
                ))}
              </select>
            </div>
          </Section>

          {/* ============================================================
           * 2. Expected Domains
           * ========================================================== */}
          <Section title="Expected Domains">
            <div className="pe__domains">
              {DOMAINS.map((d) => {
                const enabled = form.domains[d.id] != null;
                const weight = form.domains[d.id] ?? 0;
                return (
                  <div key={d.id} className="pe__domain-row">
                    <label className="pe__domain-check">
                      <input
                        type="checkbox"
                        checked={enabled}
                        onChange={() => toggleDomain(d.id)}
                      />
                      <span
                        className="pe__domain-dot"
                        style={{ background: enabled ? d.color : 'var(--border)' }}
                      />
                      <span className="pe__domain-name">{d.label}</span>
                    </label>

                    {enabled && (
                      <div className="pe__domain-slider">
                        <input
                          type="range"
                          min="0"
                          max="1"
                          step="0.05"
                          value={weight}
                          onChange={(e) => setDomainWeight(d.id, parseFloat(e.target.value))}
                        />
                        <span className="pe__domain-val">{weight.toFixed(2)}</span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Weight bar chart */}
            {Object.keys(form.domains).length > 0 && (
              <div className="pe__weight-chart">
                {DOMAINS.filter((d) => form.domains[d.id] != null).map((d) => (
                  <div key={d.id} className="pe__weight-bar-row">
                    <span className="pe__weight-bar-label">{d.label}</span>
                    <div className="pe__weight-bar-track">
                      <div
                        className="pe__weight-bar-fill"
                        style={{
                          width: `${(form.domains[d.id] / maxWeight) * 100}%`,
                          background: d.color,
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Section>

          {/* ============================================================
           * 3. Spatial Characteristics
           * ========================================================== */}
          <Section title="Spatial Characteristics">
            <div className="pe__field">
              <label className="pe__label">Spatial Type</label>
              <div className="pe__radio-group">
                {SPATIAL_TYPES.map((s) => (
                  <label key={s.id} className="pe__radio">
                    <input
                      type="radio"
                      name="spatial_type"
                      checked={form.spatial_type === s.id}
                      onChange={() => setField('spatial_type', s.id)}
                    />
                    <span>{s.label}</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="pe__field">
              <label className="pe__label">Typical Radius</label>
              <div className="pe__inline-input">
                <input
                  className="pe__input pe__input--number"
                  type="number"
                  min="0"
                  step="1"
                  value={form.typical_radius_km}
                  onChange={(e) => setField('typical_radius_km', e.target.value)}
                />
                <span className="pe__unit">km</span>
              </div>
            </div>
          </Section>

          {/* ============================================================
           * 4. Temporal Characteristics
           * ========================================================== */}
          <Section title="Temporal Characteristics">
            <div className="pe__field">
              <label className="pe__label">Temporal Type</label>
              <div className="pe__radio-group">
                {TEMPORAL_TYPES.map((t) => (
                  <label key={t.id} className="pe__radio">
                    <input
                      type="radio"
                      name="temporal_type"
                      checked={form.temporal_type === t.id}
                      onChange={() => setField('temporal_type', t.id)}
                    />
                    <span>{t.label}</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="pe__field">
              <label className="pe__label">Typical Duration</label>
              <div className="pe__inline-input">
                <input
                  className="pe__input pe__input--number"
                  type="number"
                  min="0"
                  step="0.1"
                  value={form.typical_duration_hours}
                  onChange={(e) => setField('typical_duration_hours', e.target.value)}
                />
                <span className="pe__unit">hours</span>
              </div>
            </div>

            {form.temporal_type === 'periodic' && (
              <div className="pe__field">
                <label className="pe__label">Period</label>
                <div className="pe__inline-input">
                  <input
                    className="pe__input pe__input--number"
                    type="number"
                    min="0"
                    step="0.1"
                    value={form.period_hours}
                    onChange={(e) => setField('period_hours', e.target.value)}
                  />
                  <span className="pe__unit">hours</span>
                </div>
              </div>
            )}
          </Section>

          {/* ============================================================
           * 5. Signal Thresholds (advanced, collapsible)
           * ========================================================== */}
          <div className="pe__section">
            <button
              className="pe__section-toggle"
              onClick={() => setThresholdsOpen((o) => !o)}
            >
              <span className="pe__section-title">
                Signal Thresholds
                {form.thresholds.length > 0 && (
                  <span className="pe__section-count">{form.thresholds.length}</span>
                )}
              </span>
              {thresholdsOpen ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
            </button>

            {thresholdsOpen && (
              <div className="pe__section-body">
                {/* Presets */}
                <div className="pe__threshold-presets">
                  {THRESHOLD_PRESETS.map((p) => (
                    <button
                      key={p.label}
                      className="pe__preset-btn"
                      onClick={() => addThreshold(p)}
                    >
                      <Plus size={10} /> {p.label}
                    </button>
                  ))}
                </div>

                {/* Threshold rows */}
                {form.thresholds.map((t, i) => (
                  <div key={i} className="pe__threshold-row">
                    <input
                      className="pe__input pe__input--sm"
                      type="text"
                      placeholder="key"
                      value={t.key}
                      onChange={(e) => updateThreshold(i, 'key', e.target.value)}
                    />
                    <select
                      className="pe__select pe__select--sm"
                      value={t.op}
                      onChange={(e) => updateThreshold(i, 'op', e.target.value)}
                    >
                      <option value=">">&gt;</option>
                      <option value=">=">&ge;</option>
                      <option value="<">&lt;</option>
                      <option value="<=">&le;</option>
                      <option value="==">=</option>
                    </select>
                    <input
                      className="pe__input pe__input--sm pe__input--number"
                      type="number"
                      value={t.value}
                      onChange={(e) => updateThreshold(i, 'value', parseFloat(e.target.value) || 0)}
                    />
                    <button
                      className="pe__threshold-remove"
                      onClick={() => removeThreshold(i)}
                    >
                      <Minus size={12} />
                    </button>
                  </div>
                ))}

                <button
                  className="pe__add-btn"
                  onClick={() => addThreshold(null)}
                >
                  <Plus size={11} /> Add threshold
                </button>
              </div>
            )}
          </div>

          {/* ============================================================
           * 6. Preview
           * ========================================================== */}
          <Section title="Preview">
            <div className="pe__preview-card">
              <div className="pe__preview-header">
                <span className="pe__preview-name">
                  {form.name || 'Untitled Pattern'}
                </span>
                <span className={`pe__preview-category pe__preview-category--${form.category}`}>
                  {CATEGORIES.find((c) => c.id === form.category)?.label || form.category}
                </span>
              </div>

              {form.description && (
                <p className="pe__preview-desc">{form.description}</p>
              )}

              <div className="pe__preview-domains">
                {DOMAINS.filter((d) => form.domains[d.id] != null).map((d) => (
                  <span
                    key={d.id}
                    className="pe__preview-dot"
                    style={{ background: d.color }}
                    title={`${d.label}: ${form.domains[d.id]?.toFixed(2)}`}
                  />
                ))}
              </div>

              <div className="pe__preview-meta">
                <span>{form.spatial_type} · {form.typical_radius_km} km</span>
                <span>{form.temporal_type} · {form.typical_duration_hours}h</span>
                {form.thresholds.length > 0 && (
                  <span>{form.thresholds.length} threshold(s)</span>
                )}
              </div>
            </div>

            {/* Test match */}
            <button
              className="pe__test-btn"
              disabled={!isValid || testing}
              onClick={handleTest}
            >
              {testing ? <Loader2 size={12} className="spin" /> : <FlaskConical size={12} />}
              {testing ? 'Testing…' : 'Test Match (48h)'}
            </button>

            {testResults && (
              <div className="pe__test-results">
                <div className="pe__test-summary">
                  <CheckCircle2 size={12} />
                  <span>
                    {testResults.match_count ?? testResults.matches?.length ?? 0} match(es)
                    in last 48 hours
                  </span>
                </div>
                {testResults.matches?.slice(0, 5).map((m, i) => (
                  <PatternMatchBadge key={i} patternMatch={m} />
                ))}
              </div>
            )}
          </Section>

          {/* Validation errors */}
          {validation.length > 0 && (
            <div className="pe__validation">
              {validation.map((v) => (
                <div key={v} className="pe__validation-item">
                  <AlertTriangle size={10} /> {v}
                </div>
              ))}
            </div>
          )}

          {/* API error */}
          {error && (
            <div className="pe__error">
              <AlertTriangle size={11} /> {error}
            </div>
          )}
        </div>

        {/* Footer actions */}
        <footer className="pe__footer">
          {isEdit && pattern.is_custom !== false && (
            <button
              className="pe__btn pe__btn--delete"
              disabled={deleting}
              onClick={() => {
                if (deleteConfirm) {
                  handleDelete();
                } else {
                  setDeleteConfirm(true);
                  setTimeout(() => setDeleteConfirm(false), 3000);
                }
              }}
            >
              <Trash2 size={12} />
              {deleteConfirm ? 'Confirm Delete' : 'Delete'}
            </button>
          )}

          <div className="pe__footer-right">
            <button className="pe__btn pe__btn--cancel" onClick={onClose}>
              Cancel
            </button>
            <button
              className="pe__btn pe__btn--save"
              disabled={!isValid || saving}
              onClick={handleSave}
            >
              <Save size={12} />
              {saving ? 'Saving…' : 'Save Pattern'}
            </button>
          </div>
        </footer>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Section wrapper
// ---------------------------------------------------------------------------

function Section({ title, children }) {
  return (
    <div className="pe__section">
      <div className="pe__section-title">{title}</div>
      <div className="pe__section-body">{children}</div>
    </div>
  );
}

export default memo(PatternEditor);
