import type { Capabilities, Example, MarketBrief, Run, StartRequest } from './types'

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message)
  }
}

async function request(path: string, init: RequestInit = {}) {
  let response: Response
  try {
    response = await fetch('/api' + path, {
      ...init, credentials: 'same-origin',
      headers: { ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('The local API could not be reached. Check that the backend is running.', 0)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const message = body && typeof body.error?.message === 'string'
      ? body.error.message : 'The request could not be completed. Try again.'
    throw new ApiError(message, response.status)
  }
  return response
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)).json()
}

const runPath = (id: string) => '/runs/' + encodeURIComponent(id)
export const api = {
  capabilities: (signal?: AbortSignal) => json<Capabilities>('/capabilities', { signal }),
  examples: (signal?: AbortSignal) => json<Example[]>('/examples', { signal }),
  start: (body: StartRequest) => json<Run>('/runs', { method: 'POST', body: JSON.stringify(body) }),
  run: (id: string, signal?: AbortSignal) => json<Run>(runPath(id), { signal }),
  resume: (id: string, revision: string, answers: string[]) =>
    json<Run>(runPath(id) + '/resume', { method: 'POST', body: JSON.stringify({ revision, answers }) }),
  cancel: (id: string) => json<Run>(runPath(id) + '/cancel', { method: 'POST' }),
  importReport: (body: string) => json<Run>('/reports/import', { method: 'POST', body }),
  report: (id: string, signal?: AbortSignal) => json<MarketBrief>(runPath(id) + '/report', { signal }),
  download: (id: string, type: 'json' | 'md') => request(runPath(id) + '/report.' + type),
}
