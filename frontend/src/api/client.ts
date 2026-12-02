import type {
  Aggregate, ApiKey, ApiKeyCreated, CohortQuery, FieldCatalog, Histogram,
  Lane, SavedCohort, SubjectDetail, SubjectPage, Summary, Views,
  SurvivalResult, User,
} from './types'

const BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(BASE + path, {
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...(init.headers ?? {}) },
      ...init,
    })
  } catch {
    // Network-level failure: the API is unreachable, not returning an error.
    throw new ApiError(0, "Can't reach the portal API. It may be restarting.")
  }

  if (response.status === 204) return undefined as T

  const body = await response.text()
  const parsed = body ? safeJson(body) : null

  if (!response.ok) {
    const detail =
      (parsed && typeof parsed === 'object' && 'detail' in parsed
        ? String((parsed as { detail: unknown }).detail)
        : null) ?? `Request failed (${response.status}).`
    throw new ApiError(response.status, detail)
  }
  return parsed as T
}

function safeJson(text: string): unknown {
  try { return JSON.parse(text) } catch { return null }
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: 'POST', body: JSON.stringify(body) })

export const api = {
  // auth
  me: () => request<User>('/auth/me'),
  login: (email: string, password: string) =>
    post<User>('/auth/login', { email, password }),
  register: (payload: {
    email: string; name: string; institution: string; purpose: string; password: string
  }) => post<User>('/auth/register', payload),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),

  // keys
  listKeys: () => request<ApiKey[]>('/auth/keys'),
  createKey: (name: string) =>
    post<ApiKeyCreated>(`/auth/keys?name=${encodeURIComponent(name)}`, {}),
  revokeKey: (id: number) => request<void>(`/auth/keys/${id}`, { method: 'DELETE' }),

  // metadata
  fields: () => request<FieldCatalog>('/meta/fields'),
  views: () => request<Views>('/meta/views'),
  summary: () => request<Summary>('/meta/summary'),

  // cohort
  count: (query: CohortQuery) =>
    post<{ count: number; total: number }>('/cohort/count', query),
  subjects: (query: CohortQuery & {
    limit?: number; offset?: number; sort?: string; order?: 'asc' | 'desc'
  }) => post<SubjectPage>('/subjects/query', query),
  subject: (id: string) => request<SubjectDetail>(`/subjects/${id}`),
  timeline: (query: CohortQuery & { limit?: number; offset?: number }) =>
    post<{ lanes: Lane[]; count: number }>('/subjects/timeline', query),

  // analysis
  aggregate: (query: CohortQuery & { group_by: string; limit?: number }) =>
    post<Aggregate>('/aggregate', query),
  histogram: (query: CohortQuery & { field: string; bins?: number }) =>
    post<Histogram>('/histogram', query),
  survival: (query: CohortQuery & { stratify_by?: string | null }) =>
    post<SurvivalResult>('/survival', query),

  // cohorts
  listCohorts: () => request<SavedCohort[]>('/cohorts'),
  saveCohort: (payload: { name: string; description: string; query: CohortQuery }) =>
    post<SavedCohort>('/cohorts', payload),
  getCohort: (id: number) => request<SavedCohort>(`/cohorts/${id}`),
  deleteCohort: (id: number) => request<void>(`/cohorts/${id}`, { method: 'DELETE' }),

  // export
  exportUrl: () => `${BASE}/export/csv`,
}

export async function downloadCsv(query: CohortQuery, filename: string) {
  const response = await fetch(api.exportUrl(), {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(query),
  })
  if (!response.ok) throw new ApiError(response.status, 'Export failed.')
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}
