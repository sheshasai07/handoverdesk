export type Department = { code: string; name: string }
export type User = { id: string; display_name: string; email: string; role?: 'member' | 'admin' }

export type Supporter = {
  user_id?: string | null
  external_name?: string | null
  organization?: string | null
  contribution?: string | null
}

export type Incident = {
  id: number
  incident_number: string
  headline: string
  details: string
  status: 'open' | 'in_progress' | 'completed'
  created_by: string
  owner_user_id: string | null
  created_at: string
  updated_at: string
  assigned_at: string | null
  completed_at: string | null
  version: number
  department_codes: string[]
  team_user_ids: string[]
  rca: { narrative: string; submitted_by: string; submitted_at: string } | null
  supporters: Supporter[]
}

export type IncidentEvent = {
  id: number
  event_type: string
  actor_user_id: string
  reason: string | null
  occurred_at: string
}

export type KnowledgeDocument = {
  id: number
  kind: 'technical_doc' | 'architecture' | 'library'
  module: string
  title: string
  body: string
  source_url: string | null
  version_label: string | null
  department_codes: string[]
  updated_at: string
}

export type Page<T> = { items: T[]; next_cursor: string | null }
export type IncidentFilter = {
  created_from?: string
  created_to?: string
  status?: string
  department_code?: string
  owner_user_id?: string
  limit?: number
  cursor?: string
}
export type KnowledgeFilter = {
  query?: string
  kind?: string
  module?: string
  department_code?: string
  limit?: number
  cursor?: string
}
export type Summary = { created: number; completed: number; by_status: Record<string, number> }
export type Bucket = { bucket: string; created: number; completed: number }
export type PersonActivity = { user_id: string; from: string; to: string; assigned: number; helped: number; resolved: number }
export type ChatResponse = {
  answer: string
  actions: Array<{ tool: string; incident_number?: string; document_id?: number; status?: string; version?: number }>
  references: Array<{ incident_number?: string; document_id?: number }>
  needs_input: string[]
}

export class ApiError extends Error {
  status: number
  code: string
  details: Record<string, unknown>

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

type Params = Record<string, string | number | boolean | null | undefined>

function queryString(params: Params) {
  const entries = Object.entries(params)
    .filter(([, value]) => value !== undefined && value !== null && value !== '')
    .map(([key, value]) => [key, String(value)] as [string, string])
  const encoded = new URLSearchParams(entries).toString()
  return encoded ? `?${encoded}` : ''
}

export class ApiClient {
  private baseUrl: string
  private getToken: () => string | null
  private fetcher: typeof fetch

  constructor(
    baseUrl = '',
    getToken: () => string | null = () => null,
    fetcher: typeof fetch = fetch,
  ) {
    this.baseUrl = baseUrl
    this.getToken = getToken
    this.fetcher = fetcher
  }

  private async request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' }
    const token = this.getToken()
    if (token) headers.Authorization = `Bearer ${token}`
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    let response: Response
    try {
      response = await this.fetcher(`${this.baseUrl.replace(/\/$/, '')}${path}`, {
        method,
        headers,
        ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
      })
    } catch {
      throw new ApiError(0, 'network_error', 'Could not reach the API. Check that the backend is running.')
    }
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      throw new ApiError(
        response.status,
        data?.code || 'request_failed',
        data?.message || `Request failed (${response.status})`,
        data?.details || {},
      )
    }
    return data as T
  }

  me() { return this.request<User>('/api/v1/me') }
  users(query = '') { return this.request<User[]>(`/api/v1/users${queryString({ query, limit: 100 })}`) }
  departments() { return this.request<Department[]>('/api/v1/departments') }
  searchIncidents(filters: IncidentFilter = {}) { return this.request<Page<Incident>>(`/api/v1/incidents${queryString(filters)}`) }
  getIncident(number: string) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}`) }
  getIncidentEvents(number: string) { return this.request<IncidentEvent[]>(`/api/v1/incidents/${encodeURIComponent(number)}/events`) }
  createIncident(body: Pick<Incident, 'headline' | 'details' | 'department_codes'>) { return this.request<Incident>('/api/v1/incidents', 'POST', body) }
  claimIncident(number: string, body: { owner_user_id: string; team_user_ids: string[]; version: number }) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}/claim`, 'POST', body) }
  updateIncident(number: string, body: { version: number; reason: string; headline?: string; details?: string; department_codes?: string[]; owner_user_id?: string; team_user_ids?: string[] }) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}`, 'PATCH', body) }
  closeIncident(number: string, body: { version: number; narrative: string; supporters: Supporter[] }) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}/close`, 'POST', body) }
  summary(start: string, end: string, departmentCode?: string) { return this.request<Summary>(`/api/v1/analytics/summary${queryString({ from: start, to: end, department_code: departmentCode })}`) }
  timeseries(start: string, end: string, bucket: 'day' | 'month', departmentCode?: string) { return this.request<Bucket[]>(`/api/v1/analytics/timeseries${queryString({ from: start, to: end, bucket, department_code: departmentCode })}`) }
  personActivity(userId: string, start?: string, end?: string) { return this.request<PersonActivity>(`/api/v1/analytics/people/${encodeURIComponent(userId)}${queryString({ from: start, to: end })}`) }
  searchKnowledge(filters: KnowledgeFilter = {}) { return this.request<Page<KnowledgeDocument>>(`/api/v1/knowledge${queryString(filters)}`) }
  getKnowledgeDocument(id: number) { return this.request<KnowledgeDocument>(`/api/v1/knowledge/${id}`) }
  addKnowledge(body: Pick<KnowledgeDocument, 'kind' | 'module' | 'title' | 'body' | 'department_codes'> & { source_url?: string; version_label?: string }) { return this.request<KnowledgeDocument>('/api/v1/knowledge', 'POST', body) }
  chat(message: string, allowMutations = false) { return this.request<ChatResponse>('/api/chat', 'POST', { message, allow_mutations: allowMutations }) }
}
