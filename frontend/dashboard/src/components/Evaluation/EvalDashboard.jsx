/**
 * EvalDashboard — evaluation metrics visualization overlay.
 *
 * Displays detection rate, precision, F1, confidence calibration,
 * tier performance, and evaluation history.
 */

import { useEffect, useState } from 'react';
import { X, BarChart3, Target, Shield, Clock } from 'lucide-react';
import {
  getLatestEvaluation,
  getEvaluationHistory,
} from '../../api/evaluation';
import './eval.css';

export default function EvalDashboard({ onClose }) {
  const [metrics, setMetrics] = useState(null);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [latest, hist] = await Promise.all([
          getLatestEvaluation().catch(() => null),
          getEvaluationHistory().catch(() => []),
        ]);
        if (!cancelled) {
          setMetrics(latest);
          setHistory(hist);
        }
      } catch { /* ignore */ }
      setLoading(false);
    }
    load();
    return () => { cancelled = true; };
  }, []);

  return (
    <div className="eval-overlay fade-in" onClick={onClose}>
      <div className="eval-panel" onClick={(e) => e.stopPropagation()}>
        <header className="eval-header">
          <div className="eval-title">
            <BarChart3 size={16} />
            <span>Evaluation Dashboard</span>
          </div>
          <button className="eval-close" onClick={onClose}><X size={16} /></button>
        </header>

        <div className="eval-body">
          {loading ? (
            <div className="eval-loading">Loading…</div>
          ) : metrics ? (
            <>
              <SummaryCards m={metrics} />
              <CalibrationChart cal={metrics.confidence_calibration || {}} />
              <TierTable tiers={metrics.by_tier || {}} />
              <DelayInfo m={metrics} />
              <HistoryTable rows={history} />
            </>
          ) : (
            <div className="eval-empty">
              No evaluation data. Run an evaluation first.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/* ----- Summary Cards ----- */

function SummaryCards({ m }) {
  return (
    <div className="eval-cards">
      <MetricCard
        label="Detection Rate"
        value={`${(m.detection_rate * 100).toFixed(1)}%`}
        color={m.detection_rate > 0.7 ? '#22c55e' : m.detection_rate > 0.4 ? '#f59e0b' : '#ef4444'}
        icon={<Target size={16} />}
      />
      <MetricCard
        label="Precision"
        value={`${(m.precision * 100).toFixed(1)}%`}
        color={m.precision > 0.7 ? '#22c55e' : m.precision > 0.4 ? '#f59e0b' : '#ef4444'}
        icon={<Shield size={16} />}
      />
      <MetricCard
        label="F1 Score"
        value={m.f1_score.toFixed(3)}
        color={m.f1_score > 0.6 ? '#22c55e' : m.f1_score > 0.3 ? '#f59e0b' : '#ef4444'}
        icon={<BarChart3 size={16} />}
      />
      <MetricCard
        label="FP Rate"
        value={`${(m.false_positive_rate * 100).toFixed(1)}%`}
        color={m.false_positive_rate < 0.1 ? '#22c55e' : m.false_positive_rate < 0.3 ? '#f59e0b' : '#ef4444'}
        icon={<Clock size={16} />}
      />
    </div>
  );
}

function MetricCard({ label, value, color, icon }) {
  return (
    <div className="eval-card" style={{ borderTopColor: color }}>
      <div className="eval-card__icon" style={{ color }}>{icon}</div>
      <div className="eval-card__value" style={{ color }}>{value}</div>
      <div className="eval-card__label">{label}</div>
    </div>
  );
}

/* ----- Confidence Calibration ----- */

function CalibrationChart({ cal }) {
  const buckets = Object.entries(cal).sort(([a], [b]) => a.localeCompare(b));
  if (buckets.length === 0) return null;

  return (
    <section className="eval-section">
      <h3 className="eval-section__title">Confidence Calibration</h3>
      <div className="eval-cal">
        {buckets.map(([key, data]) => (
          <div key={key} className="eval-cal__col">
            <div className="eval-cal__bars">
              <div
                className="eval-cal__bar eval-cal__bar--predicted"
                style={{ height: `${data.predicted_confidence * 100}%` }}
                title={`Predicted: ${data.predicted_confidence.toFixed(2)}`}
              />
              <div
                className="eval-cal__bar eval-cal__bar--actual"
                style={{ height: `${data.actual_accuracy * 100}%` }}
                title={`Actual: ${data.actual_accuracy.toFixed(2)}`}
              />
            </div>
            <span className="eval-cal__label">{key.split('-')[0]}</span>
          </div>
        ))}
      </div>
      <div className="eval-cal__legend">
        <span><span className="eval-cal__dot eval-cal__dot--predicted" /> Predicted</span>
        <span><span className="eval-cal__dot eval-cal__dot--actual" /> Actual</span>
      </div>
    </section>
  );
}

/* ----- Tier Table ----- */

function TierTable({ tiers }) {
  return (
    <section className="eval-section">
      <h3 className="eval-section__title">Alert Tier Performance</h3>
      <table className="eval-table">
        <thead>
          <tr><th>Tier</th><th>Total</th><th>TP</th><th>Precision</th></tr>
        </thead>
        <tbody>
          {['flash', 'priority', 'routine'].map((tier) => {
            const d = tiers[tier] || {};
            const prec = d.precision || 0;
            const color = prec > 0.7 ? '#22c55e' : prec > 0.4 ? '#f59e0b' : '#ef4444';
            return (
              <tr key={tier}>
                <td className="eval-table__tier">{tier.toUpperCase()}</td>
                <td>{d.total || 0}</td>
                <td>{d.true_positives || 0}</td>
                <td style={{ color }}>{(prec * 100).toFixed(1)}%</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

/* ----- Delay Info ----- */

function DelayInfo({ m }) {
  return (
    <section className="eval-section">
      <h3 className="eval-section__title">Detection Delay</h3>
      <div className="eval-delay">
        <span>Mean: <strong>{m.mean_detection_delay_hours?.toFixed(1) || '—'}h</strong></span>
        <span>Median: <strong>{m.median_detection_delay_hours?.toFixed(1) || '—'}h</strong></span>
      </div>
    </section>
  );
}

/* ----- History Table ----- */

function HistoryTable({ rows }) {
  if (rows.length === 0) return null;
  return (
    <section className="eval-section">
      <h3 className="eval-section__title">Evaluation History</h3>
      <table className="eval-table">
        <thead>
          <tr><th>Run</th><th>Period</th><th>F1</th><th>Recall</th><th>Prec</th></tr>
        </thead>
        <tbody>
          {rows.slice(0, 10).map((r) => (
            <tr key={r.run_id}>
              <td className="eval-table__mono">{r.run_id.replace('eval_', '')}</td>
              <td>{r.time_range_start?.slice(0, 10)}</td>
              <td>{r.f1_score?.toFixed(3)}</td>
              <td>{(r.detection_rate * 100).toFixed(0)}%</td>
              <td>{(r.precision * 100).toFixed(0)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
