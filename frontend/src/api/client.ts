import type { FiltersResponse, ReadyResponse, SearchParams, SearchResponse } from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') ?? '';

async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    signal,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // Keep default status error message
    }
    throw new Error(detail);
  }

  return (await response.json()) as T;
}

export function fetchReady(signal?: AbortSignal): Promise<ReadyResponse> {
  return fetchJson<ReadyResponse>('/ready', signal);
}

export function fetchFilters(signal?: AbortSignal): Promise<FiltersResponse> {
  return fetchJson<FiltersResponse>('/api/v1/companies/filters', signal);
}

export function searchCompanies(params: SearchParams, signal?: AbortSignal): Promise<SearchResponse> {
  const query = new URLSearchParams();
  if (params.q.length > 0) {
    query.set('q', params.q);
  }
  for (const status of params.statuses) {
    query.append('status', status);
  }
  for (const state of params.states) {
    query.append('state', state);
  }
  query.set('limit', String(params.limit));
  if (params.debug) {
    query.set('debug', 'true');
  }

  return fetchJson<SearchResponse>(`/api/v1/companies/search?${query.toString()}`, signal);
}
