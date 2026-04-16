/**
 * Evaluation API client.
 */

import { fetchJSON } from './client';

export function getLatestEvaluation() {
  return fetchJSON('/evaluation/latest');
}

export function getEvaluationHistory() {
  return fetchJSON('/evaluation/history');
}

export function getEvaluationRun(runId) {
  return fetchJSON(`/evaluation/${runId}`);
}

export function triggerEvaluation(params) {
  return fetch('/api/v1/evaluation/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  }).then((r) => r.json());
}
