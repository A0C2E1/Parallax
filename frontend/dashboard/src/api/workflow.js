/**
 * Workflow API client — acknowledge, review, audit trail, queue, stats.
 */

import { fetchJSON, postJSON } from './client';

export function acknowledgeEvent(eventId, operatorId) {
  return postJSON(`/workflow/events/${eventId}/acknowledge`, { operator_id: operatorId });
}

export function reviewEvent(eventId, operatorId, verdict, notes = '') {
  return postJSON(`/workflow/events/${eventId}/review`, { operator_id: operatorId, verdict, notes });
}

export function getEventAudit(eventId) {
  return fetchJSON(`/workflow/events/${eventId}/audit`);
}

export function getReviewQueue(limit = 100) {
  return fetchJSON('/workflow/queue', { limit });
}

export function getWorkflowStats() {
  return fetchJSON('/workflow/stats');
}
