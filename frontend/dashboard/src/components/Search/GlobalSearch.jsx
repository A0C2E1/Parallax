/**
 * GlobalSearch — full-text search across events, observations, and historical data.
 *
 * Activated by pressing '/' or clicking the search area in the top bar.
 * Real-time results with category grouping, recent searches in localStorage.
 */

import { useState, useEffect, useRef, useCallback } from 'react';
import { Search, X, Crosshair, MapPin, Archive, Radio } from 'lucide-react';
import { format } from 'date-fns';
import useStore from '../../store';
import { globalSearch } from '../../api/search';
import './global-search.css';

const RECENT_KEY = 'orbital-recent-searches';
const MAX_RECENT = 10;
const DEBOUNCE_MS = 300;

const TYPE_ICONS = {
  event: Crosshair,
  observation: Radio,
  historical: Archive,
};

const TYPE_LABELS = {
  event: 'Event',
  observation: 'Observation',
  historical: 'Historical',
};

export default function GlobalSearch() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [recent, setRecent] = useState(() => {
    try { return JSON.parse(localStorage.getItem(RECENT_KEY) || '[]'); }
    catch { return []; }
  });
  const inputRef = useRef(null);
  const debounceRef = useRef(null);
  const setSelectedEvent = useStore((s) => s.setSelectedEvent);
  const setMapState = useStore((s) => s.setMapState);

  // Listen for '/' key to focus
  useEffect(() => {
    const handler = (e) => {
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) {
        e.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, []);

  // Focus input when opened
  useEffect(() => {
    if (open && inputRef.current) inputRef.current.focus();
  }, [open]);

  // Debounced search
  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);

    if (query.length < 2) {
      setResults([]);
      return;
    }

    setLoading(true);
    debounceRef.current = setTimeout(async () => {
      try {
        const data = await globalSearch(query);
        setResults(data);
      } catch {
        setResults([]);
      }
      setLoading(false);
    }, DEBOUNCE_MS);

    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [query]);

  const handleSelect = useCallback((result) => {
    // Save to recent searches
    const updated = [query, ...recent.filter((r) => r !== query)].slice(0, MAX_RECENT);
    setRecent(updated);
    localStorage.setItem(RECENT_KEY, JSON.stringify(updated));

    // Center map if coordinates available
    if (result.lat != null && result.lon != null) {
      setMapState({ center: [result.lon, result.lat], zoom: 10 });
    }

    // Open event in evidence panel
    if (result.type === 'event') {
      setSelectedEvent({ event_id: result.id, ...result });
    }

    setOpen(false);
    setQuery('');
  }, [query, recent, setSelectedEvent, setMapState]);

  const handleRecentClick = (term) => {
    setQuery(term);
  };

  if (!open) {
    return (
      <button className="search-trigger" onClick={() => setOpen(true)} title="Search (/)">
        <Search size={13} />
        <span className="search-trigger__text">Search</span>
        <span className="search-trigger__key">/</span>
      </button>
    );
  }

  // Group results by type
  const grouped = {};
  for (const r of results) {
    if (!grouped[r.type]) grouped[r.type] = [];
    grouped[r.type].push(r);
  }

  return (
    <div className="search-overlay" onClick={() => { setOpen(false); setQuery(''); }}>
      <div className="search-modal" onClick={(e) => e.stopPropagation()}>
        {/* Input */}
        <div className="search-input-row">
          <Search size={16} className="search-input-icon" />
          <input
            ref={inputRef}
            className="search-input"
            placeholder="Search events, observations, locations..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') { setOpen(false); setQuery(''); }
            }}
          />
          {query && (
            <button className="search-clear" onClick={() => setQuery('')}>
              <X size={14} />
            </button>
          )}
        </div>

        {/* Results or recent */}
        <div className="search-results">
          {loading && <div className="search-loading">Searching...</div>}

          {!loading && query.length >= 2 && results.length === 0 && (
            <div className="search-empty">No results for "{query}"</div>
          )}

          {!loading && query.length < 2 && recent.length > 0 && (
            <div className="search-section">
              <div className="search-section__title">Recent Searches</div>
              {recent.map((term, i) => (
                <button key={i} className="search-recent" onClick={() => handleRecentClick(term)}>
                  <Search size={12} />
                  <span>{term}</span>
                </button>
              ))}
            </div>
          )}

          {!loading && Object.entries(grouped).map(([type, items]) => {
            const Icon = TYPE_ICONS[type] || MapPin;
            return (
              <div key={type} className="search-section">
                <div className="search-section__title">{TYPE_LABELS[type] || type}s</div>
                {items.map((result) => (
                  <button
                    key={result.id}
                    className="search-result"
                    onClick={() => handleSelect(result)}
                  >
                    <Icon size={14} className="search-result__icon" />
                    <div className="search-result__info">
                      <span className="search-result__title">{result.title}</span>
                      {result.snippet && (
                        <span className="search-result__snippet">{result.snippet}</span>
                      )}
                    </div>
                    <div className="search-result__meta">
                      {result.timestamp && (
                        <span className="search-result__time">
                          {format(new Date(result.timestamp), 'MMM d')}
                        </span>
                      )}
                      {result.confidence != null && (
                        <span className="search-result__conf">
                          {(result.confidence * 100).toFixed(0)}%
                        </span>
                      )}
                      {result.alert_tier && (
                        <span className={`search-result__tier search-result__tier--${result.alert_tier}`}>
                          {result.alert_tier}
                        </span>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
