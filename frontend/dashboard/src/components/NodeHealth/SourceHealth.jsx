/**
 * SourceHealth — table showing API source status from the last sweep.
 */

import { memo } from 'react';
import { formatDistanceToNow } from 'date-fns';
import './nodehealth.css';

const SourceHealth = memo(function SourceHealth({ sweep }) {
  if (!sweep) {
    return (
      <div className="source-health__empty">No sweep data available</div>
    );
  }

  const queried = sweep.sources_queried || [];
  const succeeded = new Set(sweep.sources_succeeded || []);
  const failed = new Set(sweep.sources_failed || []);

  let completedAgo = '—';
  try {
    if (sweep.completed_at) {
      completedAgo = formatDistanceToNow(new Date(sweep.completed_at), {
        addSuffix: true,
      });
    }
  } catch { /* ignore */ }

  return (
    <div className="source-health">
      <div className="source-health__summary">
        Sweep <span className="source-health__mono">{sweep.sweep_id}</span>{' '}
        completed {completedAgo} —{' '}
        <strong>{sweep.observation_count ?? 0}</strong> observations
      </div>

      <table className="source-health__table">
        <thead>
          <tr>
            <th>Source</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {queried.map((src) => {
            let status = 'disabled';
            let color = '#64748b';
            if (succeeded.has(src)) {
              status = 'OK';
              color = '#22c55e';
            } else if (failed.has(src)) {
              status = 'FAILED';
              color = '#ef4444';
            }

            return (
              <tr key={src}>
                <td className="source-health__name">{src}</td>
                <td>
                  <span
                    className="source-health__status"
                    style={{ color }}
                  >
                    <span
                      className="source-health__dot"
                      style={{ background: color }}
                    />
                    {status}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
});

export default SourceHealth;
