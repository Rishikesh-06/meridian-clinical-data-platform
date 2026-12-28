import type {
  AggregateQueryRequest,
  AggregateQueryResponse,
  CatalogOptions,
  DataQualityData,
  MethodologyData,
  OverviewData,
  PrivacyReportData,
  RQ01Data,
} from './types';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
const SESSION_KEY = 'meridian_research_session_id';

function getSessionId(): string {
  try {
    let sid = window.sessionStorage.getItem(SESSION_KEY);
    if (!sid) {
      sid = `sess_${Math.random().toString(36).slice(2, 12)}`;
      window.sessionStorage.setItem(SESSION_KEY, sid);
    }
    return sid;
  } catch {
    return 'sess_browser';
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const fullUrl = `${API_BASE_URL}${url}`;
  const resp = await fetch(fullUrl, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      'X-Session-ID': getSessionId(),
      ...(init?.headers ?? {}),
    },
  });
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const body = await resp.json();
      if (typeof body?.detail === 'string') {
        detail = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        detail = String(body.detail[0].msg);
      }
    } catch {
      // keep safe generic message
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  overview: () => fetchJson<OverviewData>('/api/v1/overview'),
  rq01: () => fetchJson<RQ01Data>('/api/v1/research-question'),
  dataQuality: () => fetchJson<DataQualityData>('/api/v1/data-quality'),
  privacyReport: () => fetchJson<PrivacyReportData>('/api/v1/privacy-report'),
  methodology: () => fetchJson<MethodologyData>('/api/v1/methodology'),
  catalogOptions: () => fetchJson<CatalogOptions>('/api/v1/catalog/options'),
  runAggregateQuery: (payload: AggregateQueryRequest) =>
    fetchJson<AggregateQueryResponse>('/api/v1/query/aggregate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
