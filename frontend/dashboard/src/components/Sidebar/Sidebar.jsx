/**
 * Sidebar — left panel containing rules status, data layer toggles,
 * alert feed, and sweep delta.
 *
 * 280 px wide, collapsible via a chevron toggle.
 */

import { useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import clsx from 'clsx';
import RulesStatus from '../Rules/RulesStatus';
import LayerPanel from './LayerPanel';
import AlertFeed from './AlertFeed';
import DeltaPanel from '../Delta/DeltaPanel';
import './sidebar.css';

export default function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);

  return (
    <aside className={clsx('sidebar', { 'sidebar--collapsed': collapsed })}>
      <button
        className="sidebar__toggle"
        onClick={() => setCollapsed((c) => !c)}
        aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
      >
        {collapsed ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
      </button>

      {!collapsed && (
        <div className="sidebar__inner">
          <RulesStatus />
          <LayerPanel />
          <AlertFeed />
          <DeltaPanel />
        </div>
      )}
    </aside>
  );
}
