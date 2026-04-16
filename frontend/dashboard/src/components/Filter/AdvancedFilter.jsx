/**
 * AdvancedFilter — multi-dimensional filter panel for observations and events.
 *
 * Filter dimensions: source types, alert tiers, confidence range, time range,
 * geographic bbox, event status, event type, and domain.
 * Active filters shown as dismissable pills. State persisted in Zustand store.
 */

import { useState } from 'react';
import { Filter, X, ChevronDown, ChevronUp } from 'lucide-react';
import clsx from 'clsx';
import useStore from '../../store';
import './advanced-filter.css';

const SOURCE_TYPES = [
  { id: 'api_acled', label: 'ACLED', domain: 'conflict' },
  { id: 'api_gdelt', label: 'GDELT', domain: 'conflict' },
  { id: 'api_firms', label: 'FIRMS', domain: 'thermal' },
  { id: 'api_adsb', label: 'ADS-B', domain: 'flight' },
  { id: 'iss_ephemeris', label: 'CelesTrak', domain: 'orbital' },
  { id: 'api_ais', label: 'AIS', domain: 'maritime' },
  { id: 'api_radiation', label: 'Radiation', domain: 'environmental' },
  { id: 'api_noaa', label: 'NOAA', domain: 'environmental' },
  { id: 'api_gps_jamming', label: 'GPS Jam', domain: 'rf' },
  { id: 'wifi_csi', label: 'WiFi CSI', domain: 'local' },
  { id: 'rf_flipper', label: 'Flipper RF', domain: 'local' },
  { id: 'sdr_hackrf', label: 'HackRF', domain: 'rf' },
  { id: 'sdr_kraken', label: 'KrakenSDR', domain: 'rf' },
  { id: 'historical_conflict', label: 'Historical', domain: 'reference' },
  { id: 'api_external', label: 'External', domain: 'other' },
];

const ALERT_TIERS = ['flash', 'priority', 'routine'];
const EVENT_STATUSES = ['tentative', 'under_review', 'reviewed', 'dismissed', 'confirmed_historical_match', 'escalated'];
const DOMAINS = ['conflict', 'thermal', 'flight', 'maritime', 'orbital', 'environmental', 'rf', 'local', 'reference'];

export default function AdvancedFilter() {
  const filters = useStore((s) => s.activeFilters);
  const setFilter = useStore((s) => s.setFilter);
  const clearFilters = useStore((s) => s.clearFilters);
  const [expanded, setExpanded] = useState(false);

  const activeCount = countActiveFilters(filters);

  const toggleArrayFilter = (key, value) => {
    const current = filters[key] || [];
    if (current.includes(value)) {
      setFilter(key, current.filter((v) => v !== value));
    } else {
      setFilter(key, [...current, value]);
    }
  };

  return (
    <div className="adv-filter">
      <button className="adv-filter__header" onClick={() => setExpanded((e) => !e)}>
        <Filter size={12} />
        <span>Filters</span>
        {activeCount > 0 && <span className="adv-filter__count">{activeCount}</span>}
        {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      {/* Active filter pills */}
      {activeCount > 0 && (
        <div className="adv-filter__pills">
          {filters.sourceTypes.map((st) => (
            <FilterPill key={st} label={st} onRemove={() => toggleArrayFilter('sourceTypes', st)} />
          ))}
          {filters.alertTiers.map((t) => (
            <FilterPill key={t} label={t.toUpperCase()} color={t === 'flash' ? '#ef4444' : t === 'priority' ? '#f59e0b' : '#3b82f6'}
              onRemove={() => toggleArrayFilter('alertTiers', t)} />
          ))}
          {filters.status.map((s) => (
            <FilterPill key={s} label={s} onRemove={() => toggleArrayFilter('status', s)} />
          ))}
          {filters.eventType && (
            <FilterPill label={`type: ${filters.eventType}`} onRemove={() => setFilter('eventType', '')} />
          )}
          {(filters.confidenceMin > 0 || filters.confidenceMax < 1) && (
            <FilterPill label={`conf: ${filters.confidenceMin}-${filters.confidenceMax}`}
              onRemove={() => { setFilter('confidenceMin', 0); setFilter('confidenceMax', 1); }} />
          )}
          <button className="adv-filter__clear" onClick={clearFilters}>Clear all</button>
        </div>
      )}

      {expanded && (
        <div className="adv-filter__body">
          {/* Source types */}
          <FilterSection title="Source Types">
            <div className="adv-filter__grid">
              {SOURCE_TYPES.map((st) => (
                <label key={st.id} className="adv-filter__checkbox">
                  <input
                    type="checkbox"
                    checked={filters.sourceTypes.includes(st.id)}
                    onChange={() => toggleArrayFilter('sourceTypes', st.id)}
                  />
                  <span>{st.label}</span>
                </label>
              ))}
            </div>
          </FilterSection>

          {/* Alert tiers */}
          <FilterSection title="Alert Tier">
            <div className="adv-filter__row">
              {ALERT_TIERS.map((t) => (
                <label key={t} className="adv-filter__checkbox">
                  <input
                    type="checkbox"
                    checked={filters.alertTiers.includes(t)}
                    onChange={() => toggleArrayFilter('alertTiers', t)}
                  />
                  <span className={`adv-filter__tier adv-filter__tier--${t}`}>{t.toUpperCase()}</span>
                </label>
              ))}
            </div>
          </FilterSection>

          {/* Confidence range */}
          <FilterSection title="Confidence Range">
            <div className="adv-filter__range">
              <input
                type="range" min="0" max="1" step="0.05"
                value={filters.confidenceMin}
                onChange={(e) => setFilter('confidenceMin', parseFloat(e.target.value))}
              />
              <span className="adv-filter__range-label">
                {(filters.confidenceMin * 100).toFixed(0)}% — {(filters.confidenceMax * 100).toFixed(0)}%
              </span>
              <input
                type="range" min="0" max="1" step="0.05"
                value={filters.confidenceMax}
                onChange={(e) => setFilter('confidenceMax', parseFloat(e.target.value))}
              />
            </div>
          </FilterSection>

          {/* Time range */}
          <FilterSection title="Time Range">
            <div className="adv-filter__row">
              <input
                type="datetime-local"
                className="adv-filter__date"
                value={filters.timeStart || ''}
                onChange={(e) => setFilter('timeStart', e.target.value || null)}
              />
              <span className="adv-filter__to">to</span>
              <input
                type="datetime-local"
                className="adv-filter__date"
                value={filters.timeEnd || ''}
                onChange={(e) => setFilter('timeEnd', e.target.value || null)}
              />
            </div>
          </FilterSection>

          {/* Event status */}
          <FilterSection title="Event Status">
            <div className="adv-filter__grid">
              {EVENT_STATUSES.map((s) => (
                <label key={s} className="adv-filter__checkbox">
                  <input
                    type="checkbox"
                    checked={filters.status.includes(s)}
                    onChange={() => toggleArrayFilter('status', s)}
                  />
                  <span>{s.replace(/_/g, ' ')}</span>
                </label>
              ))}
            </div>
          </FilterSection>

          {/* Event type text filter */}
          <FilterSection title="Event Type">
            <input
              type="text"
              className="adv-filter__text"
              placeholder="e.g. airstrike, ml_anomaly..."
              value={filters.eventType}
              onChange={(e) => setFilter('eventType', e.target.value)}
            />
          </FilterSection>

          {/* Domain filter */}
          <FilterSection title="Domain">
            <div className="adv-filter__grid">
              {DOMAINS.map((d) => (
                <label key={d} className="adv-filter__checkbox">
                  <input
                    type="checkbox"
                    checked={filters.domains.includes(d)}
                    onChange={() => toggleArrayFilter('domains', d)}
                  />
                  <span>{d}</span>
                </label>
              ))}
            </div>
          </FilterSection>
        </div>
      )}
    </div>
  );
}

function FilterSection({ title, children }) {
  return (
    <div className="adv-filter__section">
      <div className="adv-filter__section-title">{title}</div>
      {children}
    </div>
  );
}

function FilterPill({ label, color, onRemove }) {
  return (
    <span className="filter-pill" style={color ? { borderColor: color, color } : {}}>
      {label}
      <button className="filter-pill__remove" onClick={onRemove}>
        <X size={10} />
      </button>
    </span>
  );
}

function countActiveFilters(f) {
  let count = 0;
  if (f.sourceTypes.length) count += f.sourceTypes.length;
  if (f.alertTiers.length) count += f.alertTiers.length;
  if (f.confidenceMin > 0 || f.confidenceMax < 1) count++;
  if (f.timeStart || f.timeEnd) count++;
  if (f.bbox) count++;
  if (f.status.length) count += f.status.length;
  if (f.eventType) count++;
  if (f.domains.length) count += f.domains.length;
  return count;
}
