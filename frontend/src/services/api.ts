/**
 * Centralized API Client for DocuMind-AI Frontend.
 * Interacts with Django REST Framework endpoints via Vite proxy (/api).
 */
import type {
  AuthTokens,
  LoginCredentials,
  LoginResponse,
  User,
} from '../types/auth.ts'
import type {
  DashboardMetrics,
  DocumentCorrectionPayload,
  DocumentDetail,
  DocumentListItem,
  PaginatedResponse,
} from '../types/document.ts'
import type {
  ReconciliationRecord,
  ReconciliationRequestPayload,
} from '../types/reconciliation.ts'
import type {
  SearchQueryParams,
  SearchResponse,
} from '../types/search.ts'
import type { DocumentStatusResponse, ReprocessResponse } from '../types/upload.ts'

const API_BASE = '/api'
const ACCESS_TOKEN_KEY = 'documind_access_token'
const REFRESH_TOKEN_KEY = 'documind_refresh_token'
const USER_KEY = 'documind_user'

type UnauthorizedListener = () => void
const unauthorizedListeners: Set<UnauthorizedListener> = new Set()

function notifyUnauthorized() {
  unauthorizedListeners.forEach((listener) => {
    try {
      listener()
    } catch {
      // Ignore listener error
    }
  })
}

// In-flight refresh promise mutex for SEC-08 concurrent refresh handling
let refreshPromise: Promise<string | null> | null = null

export async function executeTokenRefresh(): Promise<string | null> {
  if (refreshPromise) {
    return refreshPromise
  }

  refreshPromise = (async () => {
    const refreshToken = getStoredRefreshToken()
    if (!refreshToken) {
      clearStoredAuth()
      notifyUnauthorized()
      return null
    }

    try {
      const refreshRes = await fetch(`${API_BASE}/auth/refresh/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        body: JSON.stringify({ refresh: refreshToken }),
      })

      if (refreshRes.ok) {
        const refreshData = (await refreshRes.json()) as { access: string; refresh?: string }
        if (refreshData.access) {
          const newRefresh = refreshData.refresh || refreshToken
          setStoredTokens({ access: refreshData.access, refresh: newRefresh })
          return refreshData.access
        }
      }
    } catch {
      // Network error during refresh attempt
    }

    // Refresh rejected, revoked, or failed
    clearStoredAuth()
    notifyUnauthorized()
    return null
  })().finally(() => {
    refreshPromise = null
  })

  return refreshPromise
}

export function getStoredAccessToken(): string | null {
  try {
    return localStorage.getItem(ACCESS_TOKEN_KEY)
  } catch {
    return null
  }
}

export function getStoredRefreshToken(): string | null {
  try {
    return localStorage.getItem(REFRESH_TOKEN_KEY)
  } catch {
    return null
  }
}

export function setStoredTokens(tokens: AuthTokens): void {
  try {
    localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access)
    localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh)
  } catch {
    // Ignore storage errors
  }
}

export function clearStoredAuth(): void {
  try {
    localStorage.removeItem(ACCESS_TOKEN_KEY)
    localStorage.removeItem(REFRESH_TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  } catch {
    // Ignore storage errors
  }
}

export function getStoredUser(): User | null {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? (JSON.parse(raw) as User) : null
  } catch {
    return null
  }
}

export function setStoredUser(user: User): void {
  try {
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  } catch {
    // Ignore storage errors
  }
}

export class ApiError extends Error {
  status: number
  data: unknown

  constructor(message: string, status: number, data?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

interface RequestOptions extends RequestInit {
  _isRetry?: boolean
}

async function request<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
  const url = `${API_BASE}${endpoint}`
  const headers = new Headers(options.headers || {})
  if (!headers.has('Accept')) {
    headers.set('Accept', 'application/json')
  }

  // Inject Authorization header if JWT token is stored and not explicitly overridden
  const token = getStoredAccessToken()
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  try {
    const res = await fetch(url, { ...options, headers })

    // Handle 401 Unauthorized with centralized concurrent token refresh attempt (SEC-08)
    if (res.status === 401 && !options._isRetry && !endpoint.startsWith('/auth/')) {
      const newAccessToken = await executeTokenRefresh()
      if (newAccessToken) {
        const retryHeaders = new Headers(options.headers || {})
        retryHeaders.set('Authorization', `Bearer ${newAccessToken}`)
        return request<T>(endpoint, {
          ...options,
          headers: retryHeaders,
          _isRetry: true,
        })
      }
    }

    if (!res.ok) {
      let errorBody: unknown = null
      try {
        errorBody = await res.json()
      } catch {
        errorBody = await res.text()
      }
      throw new ApiError(
        `API request failed with status ${res.status}: ${res.statusText}`,
        res.status,
        errorBody
      )
    }

    if (res.status === 204) {
      return {} as T
    }

    return (await res.json()) as T
  } catch (err: unknown) {
    if (err instanceof ApiError) {
      throw err
    }
    const message = err instanceof Error ? err.message : 'Network request failed'
    throw new ApiError(message, 0)
  }
}

export const api = {
  /**
   * Probes backend availability using the public lightweight /health/ endpoint.
   */
  async checkBackendHealth(): Promise<{ isConnected: boolean; message: string }> {
    try {
      const controller = new AbortController()
      const timeoutId = setTimeout(() => controller.abort(), 3500)
      const res = await fetch(`${API_BASE}/health/`, {
        signal: controller.signal,
        headers: { Accept: 'application/json' },
      })
      clearTimeout(timeoutId)
      if (res.ok) {
        return { isConnected: true, message: 'Backend connected' }
      }
      return { isConnected: false, message: `Status ${res.status}` }
    } catch {
      return { isConnected: false, message: 'Backend offline' }
    }
  },

  /**
   * Uploads a document via multipart/form-data with byte-level progress reporting.
   * Uses XMLHttpRequest to track accurate file transmission progress.
   */
  uploadDocument(
    file: File,
    onProgress?: (percent: number) => void,
    abortSignal?: AbortSignal
  ): Promise<DocumentListItem> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      const formData = new FormData()
      formData.append('file', file)

      if (abortSignal) {
        if (abortSignal.aborted) {
          reject(new ApiError('Upload cancelled by operator', 0))
          return
        }
        abortSignal.addEventListener('abort', () => {
          xhr.abort()
          reject(new ApiError('Upload cancelled by operator', 0))
        })
      }

      if (xhr.upload && onProgress) {
        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable && event.total > 0) {
            const percent = Math.min(100, Math.round((event.loaded / event.total) * 100))
            onProgress(percent)
          }
        }
      }

      xhr.onload = () => {
        let responseData: unknown = null
        try {
          responseData = JSON.parse(xhr.responseText)
        } catch {
          responseData = xhr.responseText
        }

        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(responseData as DocumentListItem)
        } else {
          let errorMsg = `Upload failed with status ${xhr.status}`
          if (responseData && typeof responseData === 'object') {
            const errObj = responseData as Record<string, unknown>
            if (Array.isArray(errObj.file) && errObj.file.length > 0) {
              errorMsg = String(errObj.file[0])
            } else if (errObj.error) {
              errorMsg = String(errObj.error)
            } else if (errObj.detail) {
              errorMsg = String(errObj.detail)
            }
          }
          reject(new ApiError(errorMsg, xhr.status, responseData))
        }
      }

      xhr.onerror = () => {
        reject(new ApiError('Network connection failed during upload. Check backend connectivity.', 0))
      }

      xhr.ontimeout = () => {
        reject(new ApiError('Upload timed out. The server took too long to respond.', 0))
      }

      xhr.open('POST', `${API_BASE}/documents/`, true)
      xhr.setRequestHeader('Accept', 'application/json')
      const token = getStoredAccessToken()
      if (token) {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`)
      }
      xhr.timeout = 60000 // 60s timeout for upload
      xhr.send(formData)
    })
  },

  /**
   * Polls lightweight document status for active processing jobs.
   */
  async getDocumentStatus(id: string): Promise<DocumentStatusResponse> {
    return request<DocumentStatusResponse>(`/documents/${id}/status/`)
  },

  /**
   * Requests reprocessing / retry for a failed or existing document.
   */
  async reprocessDocument(id: string, force = false): Promise<ReprocessResponse> {
    return request<ReprocessResponse>(`/documents/${id}/reprocess/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ force }),
    })
  },

  /**
   * Fetches paginated document listing with optional status and search filters.
   */
  async getDocuments(params: {
    status?: string
    validation_status?: string
    file_type?: string
    search?: string
    ordering?: string
    page?: number
    page_size?: number
  } = {}): Promise<PaginatedResponse<DocumentListItem>> {
    const searchParams = new URLSearchParams()
    if (params.status) searchParams.set('status', params.status)
    if (params.validation_status) searchParams.set('validation_status', params.validation_status)
    if (params.file_type) searchParams.set('file_type', params.file_type)
    if (params.search) searchParams.set('search', params.search)
    if (params.ordering) searchParams.set('ordering', params.ordering)
    if (params.page) searchParams.set('page', String(params.page))
    if (params.page_size) searchParams.set('page_size', String(params.page_size))

    const query = searchParams.toString()
    return request<PaginatedResponse<DocumentListItem>>(`/documents/${query ? `?${query}` : ''}`)
  },

  /**
   * Fetches full detail for a single document including extraction and validations.
   */
  async getDocumentDetail(id: string): Promise<DocumentDetail> {
    return request<DocumentDetail>(`/documents/${id}/`)
  },

  /**
   * Persists manual operator corrections to document extraction and line items.
   */
  async correctDocument(
    id: string,
    payload: DocumentCorrectionPayload
  ): Promise<DocumentDetail> {
    return request<DocumentDetail>(`/documents/${id}/correct/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    })
  },

  /**
   * Retrieves live metrics derived directly from real backend count queries.
   */
  async getDashboardMetrics(): Promise<DashboardMetrics> {
    try {
      const [totalRes, procRes, verRes, revRes, failRes] = await Promise.all([
        request<PaginatedResponse<DocumentListItem>>('/documents/?page_size=1'),
        request<PaginatedResponse<DocumentListItem>>('/documents/?status=PROCESSING&page_size=1'),
        request<PaginatedResponse<DocumentListItem>>('/documents/?validation_status=VERIFIED&page_size=1'),
        request<PaginatedResponse<DocumentListItem>>('/documents/?validation_status=NEEDS_REVIEW&page_size=1'),
        request<PaginatedResponse<DocumentListItem>>('/documents/?validation_status=FAILED&page_size=1'),
      ])

      return {
        total: totalRes.count,
        processing: procRes.count,
        verified: verRes.count,
        needsReview: revRes.count,
        failed: failRes.count,
      }
    } catch {
      // Return zeroed metrics if backend is unreachable
      return {
        total: 0,
        processing: 0,
        verified: 0,
        needsReview: 0,
        failed: 0,
      }
    }
  },

  /**
   * Retrieves the 5 most recent documents for the overview table.
   */
  async getRecentDocuments(limit = 5): Promise<DocumentListItem[]> {
    try {
      const res = await request<PaginatedResponse<DocumentListItem>>(
        `/documents/?ordering=-created_at&page_size=${limit}`
      )
      return res.results || []
    } catch {
      return []
    }
  },

  /**
   * TASK-018: Initiates cross-document reconciliation between two documents.
   */
  async runReconciliation(payload: ReconciliationRequestPayload): Promise<ReconciliationRecord> {
    return request<ReconciliationRecord>('/reconciliations/', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    })
  },

  /**
   * TASK-018: Retrieves a specific reconciliation record by ID.
   */
  async getReconciliationDetail(id: string): Promise<ReconciliationRecord> {
    return request<ReconciliationRecord>(`/reconciliations/${id}/`)
  },

  /**
   * TASK-018: Lists previous reconciliation records with optional filtering.
   */
  async getReconciliations(params?: {
    document_id?: string
    status?: string
    page?: number
    page_size?: number
  }): Promise<PaginatedResponse<ReconciliationRecord>> {
    const searchParams = new URLSearchParams()
    if (params?.document_id) searchParams.set('document_id', params.document_id)
    if (params?.status) searchParams.set('status', params.status)
    if (params?.page) searchParams.set('page', String(params.page))
    if (params?.page_size) searchParams.set('page_size', String(params.page_size))

    const qs = searchParams.toString() ? `?${searchParams.toString()}` : ''
    return request<PaginatedResponse<ReconciliationRecord>>(`/reconciliations/${qs}`)
  },

  /**
   * TASK-018: Re-runs reconciliation for an existing pair.
   */
  async reReconcile(id: string, tolerance?: number): Promise<ReconciliationRecord> {
    const body = tolerance !== undefined ? JSON.stringify({ tolerance }) : undefined
    return request<ReconciliationRecord>(`/reconciliations/${id}/re-reconcile/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body,
    })
  },

  /**
   * TASK-019: Executes full-text search across documents and extractions.
   */
  async searchDocuments(params: SearchQueryParams): Promise<SearchResponse> {
    const searchParams = new URLSearchParams()
    if (params.q) searchParams.set('q', params.q)
    if (params.status) searchParams.set('status', params.status)
    if (params.validation_status) searchParams.set('validation_status', params.validation_status)
    if (params.file_type) searchParams.set('file_type', params.file_type)
    if (params.date_from) searchParams.set('date_from', params.date_from)
    if (params.date_to) searchParams.set('date_to', params.date_to)
    if (params.supplier) searchParams.set('supplier', params.supplier)
    if (params.customer) searchParams.set('customer', params.customer)
    if (params.page) searchParams.set('page', String(params.page))
    if (params.page_size) searchParams.set('page_size', String(params.page_size))

    const qs = searchParams.toString() ? `?${searchParams.toString()}` : ''
    return request<SearchResponse>(`/documents/search/${qs}`)
  },

  /**
   * TASK-020: Authenticates user credentials and stores JWT tokens.
   */
  async login(credentials: LoginCredentials): Promise<LoginResponse> {
    const res = await request<LoginResponse>('/auth/login/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(credentials),
    })
    if (res.access && res.refresh) {
      setStoredTokens({ access: res.access, refresh: res.refresh })
    }
    if (res.user) {
      setStoredUser(res.user)
    }
    return res
  },

  /**
   * TASK-020: Refreshes access token using refresh token, supporting token rotation (SEC-08).
   */
  async refreshToken(refresh: string): Promise<{ access: string; refresh?: string }> {
    const res = await request<{ access: string; refresh?: string }>('/auth/refresh/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh }),
    })
    if (res.access) {
      const currentRefresh = res.refresh || getStoredRefreshToken() || refresh
      setStoredTokens({ access: res.access, refresh: currentRefresh })
    }
    return res
  },

  /**
   * TASK-020: Fetches currently authenticated user profile.
   */
  async getCurrentUser(): Promise<User> {
    const user = await request<User>('/auth/me/')
    setStoredUser(user)
    return user
  },

  /**
   * TASK-020: Logs out the current user session and clears credentials.
   */
  async logout(): Promise<void> {
    try {
      const refresh = getStoredRefreshToken()
      await request<void>('/auth/logout/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh }),
      })
    } catch {
      // Ignore network errors on logout
    } finally {
      clearStoredAuth()
    }
  },

  /**
   * Exposes token helper access for components and test runners.
   */
  getAccessToken(): string | null {
    return getStoredAccessToken()
  },

  getRefreshToken(): string | null {
    return getStoredRefreshToken()
  },

  getStoredUser(): User | null {
    return getStoredUser()
  },

  setStoredTokens(tokens: AuthTokens): void {
    setStoredTokens(tokens)
  },

  clearStoredAuth(): void {
    clearStoredAuth()
  },

  /**
   * Subscribes to unauthorized 401 events for automatic UI redirection.
   */
  onUnauthorized(callback: UnauthorizedListener): () => void {
    unauthorizedListeners.add(callback)
    return () => {
      unauthorizedListeners.delete(callback)
    }
  },
}
