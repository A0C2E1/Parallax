/**
 * RulesStatus — compact rules engine status indicator + dropdown.
 *
 * Shows active rule count in the sidebar header. Expands to a dropdown
 * with rule list, toggle switches, and last evaluation stats.
 */

import { useEffect, useState, useCallback } from 'react';
import { Shield, ChevronDown, ChevronUp } from 'lucide-react';
import clsx from 'clsx';
import useStore from '../../store';
import './rules.css';

const SEVERITY_COLORS = {
  flash: '#ef4444',
  priority: '#f59e0b',
  routine: '#3b82f6',
};

export default function RulesStatus() {
  const rules = useStore((s) => s.rules);
  const rulesStats = useStore((s) => s.rulesStats);
  const fetchRules = useStore((s) => s.fetchRules);
  const fetchRulesStats = useStore((s) => s.fetchRulesStats);
  const toggleRule = useStore((s) => s.toggleRule);

  const [open, setOpen] = useState(false);

  useEffect(() => {
    fetchRules();
    fetchRulesStats();
    const id = setInterval(fetchRulesStats, 30_000);
    return () => clearInterval(id);
  }, [fetchRules, fetchRulesStats]);

  const activeCount = rules.filter((r) => r.enabled).length;

  return (
    <div className="rules-status">
      <button
        className="rules-status__trigger"
        onClick={() => setOpen((o) => !o)}
      >
        <Shield size={12} />
        <span>
          RULES: <strong>{activeCount}</strong> active
        </span>
        {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      {open && (
        <div className="rules-status__dropdown fade-in">
          {/* Stats summary */}
          {rulesStats && rulesStats.sweep_id && (
            <div className="rules-stats">
              <span>
                {rulesStats.observations_evaluated} obs →{' '}
                {rulesStats.matches_found} matches →{' '}
                {rulesStats.events_created} events
                <span className="rules-stats__time">
                  ({rulesStats.duration_seconds}s)
                </span>
              </span>

              {rulesStats.matches_by_tier && (
                <div className="rules-stats__tiers">
                  <span style={{ color: SEVERITY_COLORS.flash }}>
                    {rulesStats.matches_by_tier.flash || 0} FLASH
                  </span>
                  <span style={{ color: SEVERITY_COLORS.priority }}>
                    {rulesStats.matches_by_tier.priority || 0} PRI
                  </span>
                  <span style={{ color: SEVERITY_COLORS.routine }}>
                    {rulesStats.matches_by_tier.routine || 0} RTN
                  </span>
                </div>
              )}
            </div>
          )}

          {/* Rule list */}
          <div className="rules-list">
            {rules.map((rule) => (
              <RuleRow
                key={rule.rule_id}
                rule={rule}
                onToggle={() => toggleRule(rule.rule_id)}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function RuleRow({ rule, onToggle }) {
  return (
    <div className="rule-row">
      <span
        className="rule-row__severity"
        style={{ background: SEVERITY_COLORS[rule.severity] || '#3b82f6' }}
      />
      <span className="rule-row__name" title={rule.description}>
        {rule.rule_name}
      </span>
      <button
        className={clsx('rule-row__toggle', {
          'rule-row__toggle--on': rule.enabled,
        })}
        onClick={onToggle}
      >
        <span className="rule-row__knob" />
      </button>
    </div>
  );
}
