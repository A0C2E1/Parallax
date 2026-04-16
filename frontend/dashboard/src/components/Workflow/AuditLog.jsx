/**
 * AuditLog — chronological audit trail for a candidate event.
 *
 * Shows all operator actions: acknowledge, review, dismiss, escalate, notes.
 * Color-coded by action type. Fetches from workflow API.
 */

import { useEffect, useState } from 'react';
import { format } from 'date-fns';
import { getEventAudit } from '../../api/workflow';
import './workflow.css';

const ACTION_CONFIG = {
  acknowledged: { label: 'Acknowledged', color: '#06b6d4', icon: '\u25B6' },
  reviewed_confirmed: { label: 'Confirmed', color: '#22c55e', icon: '\u2713' },
  reviewed_dismissed: { label: 'Dismissed', color: '#64748b', icon: '\u2717' },
  reviewed_escalated: { label: 'Escalated', color: '#f59e0b', icon: '\u25B2' },
  notes_added: { label: 'Note added', color: '#94a3b8', icon: '\u270E' },
};

export default function AuditLog({ eventId }) {
  const [trail, setTrail] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!eventId) return;
    let cancelled = false;

    async function load() {
      try {
        const data = await getEventAudit(eventId);
        if (!cancelled) setTrail(data);
      } catch { /* ignore */ }
      if (!cancelled) setLoading(false);
    }

    load();
    return () => { cancelled = true; };
  }, [eventId]);

  if (loading) {
    return <div className="audit-log__loading">Loading audit trail...</div>;
  }

  if (trail.length === 0) {
    return <div className="audit-log__empty">No actions recorded</div>;
  }

  return (
    <div className="audit-log">
      {trail.map((entry) => {
        const config = ACTION_CONFIG[entry.action] || {
          label: entry.action, color: '#64748b', icon: '\u2022',
        };

        return (
          <div key={entry.audit_id} className="audit-entry">
            <div className="audit-entry__line" style={{ borderColor: config.color }} />
            <div className="audit-entry__dot" style={{ background: config.color }}>
              {config.icon}
            </div>
            <div className="audit-entry__content">
              <div className="audit-entry__header">
                <span className="audit-entry__action" style={{ color: config.color }}>
                  {config.label}
                </span>
                <span className="audit-entry__operator">{entry.operator_id}</span>
                <span className="audit-entry__time">
                  {format(new Date(entry.timestamp), 'MMM d, HH:mm')}
                </span>
              </div>
              {entry.previous_status && entry.new_status && (
                <div className="audit-entry__transition">
                  {entry.previous_status} → {entry.new_status}
                </div>
              )}
              {entry.notes && (
                <div className="audit-entry__notes">{entry.notes}</div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
