/**
 * TimelinePanel — bottom panel containing the D3 timeline, optional recurrence
 * markers overlay, and replay controls.
 *
 * 240 px tall, collapsible to a 32 px header bar.
 */

import { useState } from 'react';
import { ChevronDown, ChevronUp, Clock, Repeat } from 'lucide-react';
import clsx from 'clsx';
import TimelineView from './TimelineView';
import ReplayControls from './ReplayControls';
import RecurrenceMarkers from './RecurrenceMarkers';
import './timeline.css';

export default function TimelinePanel() {
  const [collapsed, setCollapsed] = useState(false);
  const [showRecurrence, setShowRecurrence] = useState(false);

  return (
    <div className={clsx('timeline-panel', { 'timeline-panel--collapsed': collapsed })}>
      <div className="timeline-panel__header-row">
        <button
          className="timeline-panel__toggle"
          onClick={() => setCollapsed((c) => !c)}
        >
          {collapsed ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          <Clock size={12} />
          <span>Timeline</span>
        </button>

        {!collapsed && (
          <button
            className={clsx('timeline-panel__recurrence-toggle', {
              'timeline-panel__recurrence-toggle--active': showRecurrence,
            })}
            onClick={() => setShowRecurrence((v) => !v)}
            title={showRecurrence ? 'Hide recurrence markers' : 'Show recurrence markers'}
          >
            <Repeat size={11} />
            <span>Recurrence</span>
          </button>
        )}
      </div>

      {!collapsed && (
        <div className="timeline-panel__body">
          <div className="timeline-panel__chart">
            <TimelineView />
          </div>
          {showRecurrence && <RecurrenceMarkers />}
          <ReplayControls />
        </div>
      )}
    </div>
  );
}
