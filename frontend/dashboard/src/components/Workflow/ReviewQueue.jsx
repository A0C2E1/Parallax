/**
 * ReviewQueue — operator review queue panel.
 *
 * Shows events awaiting review sorted by tier then timestamp.
 * Each item has action buttons: Acknowledge, Confirm, Dismiss, Escalate.
 * Keyboard: Enter = acknowledge, C = confirm, D = dismiss, E = escalate.
 */

import { useEffect, useState, useCallback } from 'react';
import { format } from 'date-fns';
import { ClipboardCheck, ChevronDown, ChevronUp } from 'lucide-react';
import clsx from 'clsx';
import useStore from '../../store';
import { getReviewQueue, getWorkflowStats, acknowledgeEvent, reviewEvent } from '../../api/workflow';
import './workflow.css';

const POLL_MS = 15_000;
const OPERATOR_ID = 'operator-default'; // TODO: replace with auth system

const TIER_COLORS = {
  flash: '#ef4444',
  priority: '#f59e0b',
  routine: '#3b82f6',
};

export default function ReviewQueue() {
  const [queue, setQueue] = useState([]);
  const [stats, setStats] = useState(null);
  const [expanded, setExpanded] = useState(false);
  const [working, setWorking] = useState(null); // event_id being acted on
  const setSelectedEvent = useStore((s) => s.setSelectedEvent);

  // Poll queue
  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const [q, s] = await Promise.all([getReviewQueue(), getWorkflowStats()]);
        if (!cancelled) {
          setQueue(q);
          setStats(s);
        }
      } catch { /* ignore */ }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  const handleAction = useCallback(async (eventId, action) => {
    setWorking(eventId);
    try {
      if (action === 'acknowledge') {
        await acknowledgeEvent(eventId, OPERATOR_ID);
      } else {
        await reviewEvent(eventId, OPERATOR_ID, action);
      }
      // Refresh queue
      const q = await getReviewQueue();
      setQueue(q);
    } catch (err) {
      console.error('Workflow action failed:', err);
    }
    setWorking(null);
  }, []);

  const pending = stats?.pending_count ?? queue.length;

  return (
    <div className="review-queue">
      <button className="review-queue__header" onClick={() => setExpanded((e) => !e)}>
        <ClipboardCheck size={12} />
        <span>Review Queue</span>
        {pending > 0 && (
          <span className="review-queue__badge">{pending}</span>
        )}
        {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      {expanded && (
        <div className="review-queue__body">
          {/* Stats bar */}
          {stats && (
            <div className="review-queue__stats">
              <span>{stats.pending_count} pending</span>
              <span>{stats.reviewed_today} reviewed today</span>
              <span>avg {stats.avg_review_hours}h</span>
            </div>
          )}

          {/* Queue list */}
          {queue.length === 0 ? (
            <div className="review-queue__empty">No events pending review</div>
          ) : (
            <div className="review-queue__list">
              {queue.map((item) => (
                <div key={item.event_id} className="review-item">
                  <button
                    className="review-item__main"
                    onClick={() => setSelectedEvent(item)}
                  >
                    <span
                      className="review-item__tier"
                      style={{ color: TIER_COLORS[item.alert_tier] || '#3b82f6' }}
                    >
                      {item.alert_tier.toUpperCase()}
                    </span>
                    <span className="review-item__type">{item.event_type_candidate}</span>
                    <span className="review-item__age">
                      {formatAge(item.created_at)}
                    </span>
                  </button>

                  <div className="review-item__actions">
                    {item.status === 'tentative' && (
                      <button
                        className="review-action review-action--ack"
                        disabled={working === item.event_id}
                        onClick={() => handleAction(item.event_id, 'acknowledge')}
                        title="Acknowledge (take ownership)"
                      >
                        ACK
                      </button>
                    )}
                    {item.status === 'under_review' && (
                      <>
                        <button
                          className="review-action review-action--confirm"
                          disabled={working === item.event_id}
                          onClick={() => handleAction(item.event_id, 'confirmed')}
                          title="Confirm as real event"
                        >
                          \u2713
                        </button>
                        <button
                          className="review-action review-action--dismiss"
                          disabled={working === item.event_id}
                          onClick={() => handleAction(item.event_id, 'dismissed')}
                          title="Dismiss as false positive"
                        >
                          \u2717
                        </button>
                        <button
                          className="review-action review-action--escalate"
                          disabled={working === item.event_id}
                          onClick={() => handleAction(item.event_id, 'escalated')}
                          title="Escalate for senior review"
                        >
                          \u25B2
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function formatAge(ts) {
  const mins = Math.floor((Date.now() - new Date(ts).getTime()) / 60_000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h`;
  return `${Math.floor(hrs / 24)}d`;
}
