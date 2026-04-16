/**
 * CSI intelligence API client.
 */

import { fetchJSON } from './client';

export function getCSIStatus() {
  return fetchJSON('/csi/status');
}

export function getCSIHistory(nodeId, minutes = 60) {
  return fetchJSON(`/csi/history/${nodeId}`, { minutes });
}

export function getCSIBaseline(nodeId) {
  return fetchJSON(`/csi/baseline/${nodeId}`);
}

export function resetCSIBaseline(nodeId) {
  return fetch(`/api/v1/csi/baseline/${nodeId}/reset`, { method: 'POST' })
    .then((r) => r.json());
}
