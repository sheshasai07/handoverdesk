export type IncidentModule = 'creation' | 'retrieval' | 'assignment' | 'rca' | 'updates'
export type Department = { code: string; name: string }
export type User = { id: string; display_name: string; email: string; role?: 'member' | 'admin' }
export type LoginSession = { access_token: string; token_type: 'bearer'; user: User }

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
  status: 'open' | 'assigned' | 'pending' | 'completed'
  priority: 1 | 2 | 3
  request_id: string | null
  submitted_by_username: string
  submitted_by_name: string
  department_names: string[]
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

export type IncidentSummary = Pick<Incident, 'id' | 'incident_number' | 'headline' | 'priority' | 'status' | 'created_by' | 'owner_user_id' | 'created_at' | 'updated_at' | 'assigned_at' | 'completed_at' | 'version' | 'submitted_by_username' | 'submitted_by_name' | 'department_codes' | 'department_names' | 'team_user_ids'>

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
  kb_name: string
  written_by: string
  submitted_by: string
  submitted_by_name: string
  submitted_at: string
  attachment: { filename: string; content_type: string; size_bytes: number; uploaded_at: string } | null
}

export type KnowledgeUploadInput = { kb_name: string; written_by: string; department_codes: string[]; filename: string; data: string }
export type ChatMessage = { role: 'user' | 'assistant'; content: string }
export type ChatAttachment = { kind: 'image' | 'audio' | 'file'; filename: string; data: string }
export type ChatResult = { answer: string; actions: Array<{ operation: string; incident_number?: string; document_id?: number }>; references: Array<{ incident_number?: string; document_id?: number }>; needs_input: string[] }
export type ChatEvent = { type: string; agent?: string; stage?: string; status?: string; message?: string; text?: string; target?: string; input?: unknown; output?: unknown; result?: ChatResult }
export type Page<T> = { items: T[]; next_cursor: string | null }
export type IncidentFilter = {
  query?: string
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
export type IncidentCreateInput = { headline: string; details: string; department_codes: string[]; custom_departments?: string[]; priority: 1 | 2 | 3; request_id?: string }
export type AdminTable = { name: string; label: string }
export type AdminTablePage = { table: string; columns: string[]; items: Record<string, unknown>[]; total: number; limit: number; offset: number }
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
  private pendingReads = new Map<string, Promise<unknown>>()

  constructor(
    baseUrl = '',
    getToken: () => string | null = () => null,
    fetcher: typeof fetch = fetch,
  ) {
    this.baseUrl = baseUrl
    this.getToken = getToken
    // Browser fetch expects the global object as its receiver.
    this.fetcher = fetcher.bind(globalThis)
  }

  private request<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
    if (method !== 'GET') this.pendingReads.clear()
    if (method !== 'GET' || signal) return this.sendRequest<T>(path, method, body, signal)
    const key = `${this.getToken() || ''}:${path}`
    const pending = this.pendingReads.get(key)
    if (pending) return pending as Promise<T>
    const read = this.sendRequest<T>(path, method, body).finally(() => { if (this.pendingReads.get(key) === read) this.pendingReads.delete(key) })
    this.pendingReads.set(key, read)
    return read
  }

  private async sendRequest<T>(path: string, method: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' }
    const token = this.getToken()
    if (token) headers.Authorization = `Bearer ${token}`
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    let response: Response
    const timeout = AbortSignal.timeout(method === 'GET' ? 20000 : 60000)
    const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout
    let data: any
    try {
      response = await this.fetcher(`${this.baseUrl.replace(/\/$/, '')}${path}`, {
        method,
        headers,
        signal: requestSignal,
        ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
      })
      data = await response.json().catch((cause) => { if (requestSignal.aborted) throw cause; return null })
    } catch {
      if (signal?.aborted) throw new DOMException('Request cancelled', 'AbortError')
      if (timeout.aborted) throw new ApiError(408, 'request_timeout', 'The API took too long to respond. Retry, and check the backend connection if it continues.')
      throw new ApiError(0, 'network_error', 'Could not reach the API. Check that the backend is running.')
    }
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

  login(username: string, password: string) { return this.request<LoginSession>('/api/v1/auth/login', 'POST', { username, password }) }
  me() { return this.request<User>('/api/v1/me') }
  users(query = '') { return this.request<User[]>(`/api/v1/users${queryString({ query, limit: 100 })}`) }
  departments() { return this.request<Department[]>('/api/v1/departments') }
  searchIncidents(filters: IncidentFilter = {}, module: IncidentModule = 'retrieval') { return this.request<Page<IncidentSummary>>(`/api/v1/incidents${queryString({ ...filters, module, summary: true })}`) }
  getIncident(number: string, module: IncidentModule = 'retrieval', signal?: AbortSignal) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}${queryString({ module })}`, 'GET', undefined, signal) }
  getIncidentEvents(number: string, module: IncidentModule = 'retrieval', signal?: AbortSignal) { return this.request<IncidentEvent[]>(`/api/v1/incidents/${encodeURIComponent(number)}/events${queryString({ module, summary: true })}`, 'GET', undefined, signal) }
  createIncident(body: IncidentCreateInput) { return this.request<Incident>('/api/v1/incidents', 'POST', body) }
  adminTables() { return this.request<AdminTable[]>('/api/v1/admin/tables') }
  adminTable(name: string, offset = 0) { return this.request<AdminTablePage>(`/api/v1/admin/tables/${encodeURIComponent(name)}${queryString({ offset, limit: 25 })}`) }
  claimIncident(number: string, body: { owner_user_id: string; team_user_ids: string[]; version: number }) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}/claim`, 'POST', body) }
  updateIncident(number: string, body: { version: number; reason: string; headline?: string; details?: string; department_codes?: string[]; owner_user_id?: string; team_user_ids?: string[]; priority?: number; status?: 'open' | 'assigned' | 'pending' }) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}`, 'PATCH', body) }
  closeIncident(number: string, body: { version: number; narrative: string; supporters: Supporter[] }) { return this.request<Incident>(`/api/v1/incidents/${encodeURIComponent(number)}/close`, 'POST', body) }
  summary(start: string, end: string, departmentCode?: string) { return this.request<Summary>(`/api/v1/analytics/summary${queryString({ from: start, to: end, department_code: departmentCode })}`) }
  timeseries(start: string, end: string, bucket: 'day' | 'month', departmentCode?: string) { return this.request<Bucket[]>(`/api/v1/analytics/timeseries${queryString({ from: start, to: end, bucket, department_code: departmentCode })}`) }
  personActivity(userId: string, start?: string, end?: string) { return this.request<PersonActivity>(`/api/v1/analytics/people/${encodeURIComponent(userId)}${queryString({ from: start, to: end })}`) }
  searchKnowledge(filters: KnowledgeFilter = {}) { return this.request<Page<KnowledgeDocument>>(`/api/v1/knowledge${queryString(filters)}`) }
  getKnowledgeDocument(id: number) { return this.request<KnowledgeDocument>(`/api/v1/knowledge/${id}`) }
  addKnowledge(body: Pick<KnowledgeDocument, 'kind' | 'module' | 'title' | 'body' | 'department_codes'> & { source_url?: string; version_label?: string }) { return this.request<KnowledgeDocument>('/api/v1/knowledge', 'POST', body) }
  uploadKnowledge(body: KnowledgeUploadInput) { return this.request<KnowledgeDocument>('/api/v1/knowledge/uploads', 'POST', body) }
  async downloadKnowledgeFile(id: number): Promise<Blob> {
    const token = this.getToken()
    let response: Response
    try { response = await this.fetcher(`${this.baseUrl.replace(/\/$/, '')}/api/v1/knowledge/${id}/file`, { headers: token ? { Authorization: `Bearer ${token}` } : {} }) }
    catch { throw new ApiError(0, 'network_error', 'Could not download the document. Check the backend connection.') }
    if (!response.ok) { const error = await response.json().catch(() => null); throw new ApiError(response.status, error?.code || 'download_failed', error?.message || 'Could not download the document.') }
    return response.blob()
  }
  requestKnowledge(body: { document_id?: number; title?: string }) { return this.request<KnowledgeDocument>('/api/v1/knowledge/requests', 'POST', body) }
  modules() { return this.request<Array<{ module: string; label: string }>>('/api/v1/modules') }
  async streamChat(body: { message: string; history: ChatMessage[]; attachments: ChatAttachment[]; allow_mutations: boolean }, onEvent: (event: ChatEvent) => void, signal: AbortSignal): Promise<void> {
    const token = this.getToken()
    const response = await this.fetcher(`${this.baseUrl.replace(/\/$/, '')}/api/chat`, {
      method: 'POST', signal,
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ ...body, stream: true }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => null)
      throw new ApiError(response.status, error?.code || 'chat_failed', error?.message || `Chat failed (${response.status})`)
    }
    if (!response.body) throw new Error('The server did not return a response stream.')
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = '', completed = false, receivedResult = false
    const consume = (frame: string) => {
      const data = frame.split('\n').filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trimStart()).join('\n')
      if (!data) return
      const event = JSON.parse(data) as ChatEvent
      if (event.type === 'error') throw new Error(event.message || 'Chat could not complete this request.')
      if (event.type === 'result' && event.result) receivedResult = true
      if (event.type === 'done') completed = true
      onEvent(event)
    }
    try {
      while (!completed) {
        const { value, done } = await reader.read()
        buffer += decoder.decode(value, { stream: !done }).replace(/\r/g, '')
        let boundary: number
        while ((boundary = buffer.indexOf('\n\n')) >= 0) { consume(buffer.slice(0, boundary)); buffer = buffer.slice(boundary + 2) }
        if (buffer.length > 2_000_000) throw new Error('The response stream was too large.')
        if (done) break
      }
      if (!completed || !receivedResult) throw new Error('Chat disconnected before completing. Check the relevant section before retrying a change.')
    } finally { await reader.cancel().catch(() => undefined); reader.releaseLock() }
  }
}
