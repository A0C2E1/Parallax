/**
 * AlertFeed — scrollable live feed of candidate events sorted by urgency.
 *
 * Auto-refreshes every 30 s. FLASH-tier alerts render with a pulsing red
 * glow. Clicking an alert opens the evidence panel.
 */

import { useEffect, useCallback, useMemo } from 'react';
import { AlertTriangle } from 'lucide-react';
import useStore from '../../store';
import AlertCard from './AlertCard';
import './sidebar.css';

/** Sort priority: flash > priority > routine, then by confidence desc. */
const TIER_ORDER = { flash: 0, priority: 1, routine: 2 };

function sortAlerts(events) {
  return [...events].sort((a, b) => {
    const ta = TIER_ORDER[a.alert_tier] ?? 3;
    const tb = TIER_ORDER[b.alert_tier] ?? 3;
    if (ta !== tb) return ta - tb;
    return (b.confidence_score ?? 0) - (a.confidence_score ?? 0);
  });
}

export default function AlertFeed() {
  const events = useStore((s) => s.events);
  const fetchEvents = useStore((s) => s.fetchEvents);
  const selectedEvent = useStore((s) => s.selectedEvent);
  const setSelectedEvent = useStore((s) => s.setSelectedEvent);

  // Initial fetch + 30 s polling
  useEffect(() => {
    fetchEvents({ limit: 50 });
    const id = setInterval(() => fetchEvents({ limit: 50 }), 30_000);
    return () => clearInterval(id);
  }, [fetchEvents]);

  const sorted = useMemo(() => sortAlerts(events), [events]);

  const handleClick = useCallback(
    (evt) => {
      setSelectedEvent({ ...evt, _type: 'event' });
    },
    [setSelectedEvent],
  );

  const alertCount = sorted.filter(
    (e) => e.alert_tier === 'flash' || e.alert_tier === 'priority',
  ).length;

  return (
    <section className="alert-feed">
      <h3 className="alert-feed__heading">
        <AlertTriangle size={13} />
        <span>Alert Feed</span>
        {alertCount > 0 && (
          <span className="alert-feed__badge">{alertCount}</span>
        )}
      </h3>

      <div className="alert-feed__list">
        {sorted.length === 0 ? (
          <div className="alert-feed__empty">No alerts</div>
        ) : (
          sorted.map((evt) => (
            <AlertCard
              key={evt.event_id}
              event={evt}
              isSelected={selectedEvent?.event_id === evt.event_id}
              onClick={() => handleClick(evt)}
            />
          ))
        )}
      </div>
    </section>
  );
}
