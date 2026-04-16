/**
 * ModelStatus — model registry and inference health panel.
 *
 * Displays all registered models with version, type, status, metrics,
 * and inference service connectivity.
 */

import { useEffect, useState } from 'react';
import { Brain, Check, X, Clock, Activity } from 'lucide-react';
import clsx from 'clsx';
import { fetchJSON } from '../../api/client';
import './models.css';

const STATUS_COLORS = {
  deployed: '#22c55e',
  trained: '#f59e0b',
  retired: '#64748b',
};

export default function ModelStatus({ onClose }) {
  const [models, setModels] = useState([]);
  const [inferenceHealth, setInferenceHealth] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [modelsData, healthData] = await Promise.all([
          fetchJSON('/models/'),
          fetchJSON('/models/inference/health'),
        ]);
        if (cancelled) return;
        setModels(modelsData);
        setInferenceHealth(healthData);
      } catch (err) {
        console.error('Failed to load model data:', err);
      }
      setLoading(false);
    }

    load();
    return () => { cancelled = true; };
  }, []);

  return (
    <div className="model-overlay fade-in" onClick={onClose}>
      <div className="model-panel slide-in-right" onClick={(e) => e.stopPropagation()}>
        <header className="model-panel__header">
          <div className="model-panel__title">
            <Brain size={16} />
            <span>Model Registry</span>
          </div>
          <button className="model-panel__close" onClick={onClose}>
            <X size={16} />
          </button>
        </header>

        <div className="model-panel__body">
          {loading ? (
            <div className="model-panel__loading">Loading…</div>
          ) : (
            <>
              {/* Inference service status */}
              <section className="model-section">
                <h3 className="model-section__heading">Inference Service</h3>
                <InferenceCard health={inferenceHealth} />
              </section>

              {/* Model list */}
              <section className="model-section">
                <h3 className="model-section__heading">
                  Registered Models ({models.length})
                </h3>
                <div className="model-list">
                  {models.map((m) => (
                    <ModelCard key={m.model_id} model={m} />
                  ))}
                  {models.length === 0 && (
                    <div className="model-empty">No models registered</div>
                  )}
                </div>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function InferenceCard({ health }) {
  if (!health) return <div className="model-empty">No data</div>;

  const ok = health.status === 'healthy';

  return (
    <div className={clsx('inference-card', ok ? 'inference-card--ok' : 'inference-card--err')}>
      <div className="inference-card__status">
        {ok ? <Check size={14} /> : <X size={14} />}
        <span>{health.status.toUpperCase()}</span>
      </div>
      {health.latency_ms != null && (
        <span className="inference-card__latency">
          <Clock size={11} /> {health.latency_ms.toFixed(0)} ms
        </span>
      )}
      {health.models_loaded && (
        <span className="inference-card__loaded">
          <Activity size={11} /> Models loaded
        </span>
      )}
    </div>
  );
}

function ModelCard({ model }) {
  const meta = model.metadata || {};
  const status = model.status || 'trained';
  const color = STATUS_COLORS[status] || STATUS_COLORS.trained;
  const metrics = meta.training_metrics || {};

  return (
    <div className="model-card">
      <div className="model-card__header">
        <span className="model-card__id">{model.model_id}</span>
        <span className="model-card__status" style={{ color, borderColor: `${color}55` }}>
          {status.toUpperCase()}
        </span>
      </div>

      <div className="model-card__meta">
        {meta.model_type && (
          <span className="model-card__type">{meta.model_type}</span>
        )}
        {meta.training_samples && (
          <span>{meta.training_samples.toLocaleString()} samples</span>
        )}
        {meta.feature_count && (
          <span>{meta.feature_count} features</span>
        )}
      </div>

      {metrics.anomaly_rate != null && (
        <div className="model-card__metrics">
          <div className="model-card__metric">
            <span className="model-card__metric-label">Anomaly rate</span>
            <span className="model-card__metric-value">
              {(metrics.anomaly_rate * 100).toFixed(1)}%
            </span>
          </div>
          {metrics.score_mean != null && (
            <div className="model-card__metric">
              <span className="model-card__metric-label">Score μ/σ</span>
              <span className="model-card__metric-value">
                {metrics.score_mean.toFixed(3)} / {(metrics.score_std || 0).toFixed(3)}
              </span>
            </div>
          )}
        </div>
      )}

      {model.registered_at && (
        <div className="model-card__date">
          Registered: {new Date(model.registered_at).toLocaleDateString()}
        </div>
      )}
    </div>
  );
}
