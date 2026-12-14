import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from './api'
import type { Capabilities, Example, MarketBrief, Run, StartRequest } from './types'

const ACTIVE = new Set(['running', 'discovering', 'analyzing', 'generating_report', 'cancelling'])
const KEY = 'scout.currentRun'
export const busy = (run: Run | null) => run !== null && ACTIVE.has(run.status)
const message = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong. Try again.'
const aborted = (error: unknown) => error instanceof DOMException && error.name === 'AbortError'

export function useWorkspace() {
  const [runId, setRunId] = useState(() => {
    const stored = sessionStorage.getItem(KEY)
    return stored && /^[a-f0-9-]{36}$/i.test(stored) ? stored : null
  })
  const [run, setRun] = useState<Run | null>(null)
  const [report, setReport] = useState<MarketBrief | null>(null)
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null)
  const [examples, setExamples] = useState<Example[]>([])
  const [error, setError] = useState<string | null>(null)
  const [connecting, setConnecting] = useState(false)
  const [pending, setPending] = useState(false)
  const [revision, setRevision] = useState(0)
  const [bootstrap, setBootstrap] = useState(0)
  const submitting = useRef(false)
  const operation = useRef(0)
  const cache = useRef<{ id: string; report: MarketBrief } | null>(null)

  useEffect(() => {
    const abort = new AbortController()
    setConnecting(true)
    Promise.all([api.capabilities(abort.signal), api.examples(abort.signal)]).then(([caps, catalog]) => {
      setCapabilities(caps)
      setExamples(catalog)
    }).catch((problem) => {
      if (!aborted(problem)) setError(message(problem))
    }).finally(() => {
      if (!abort.signal.aborted) setConnecting(false)
    })
    return () => abort.abort()
  }, [bootstrap])

  const remember = useCallback((next: Run) => {
    sessionStorage.setItem(KEY, next.id)
    setRun(next)
    setRunId(next.id)
  }, [])

  useEffect(() => {
    if (!runId) return
    const abort = new AbortController()
    const marker = operation.current
    let timer: ReturnType<typeof setTimeout>
    let failures = 0
    async function refresh(id: string) {
      try {
        const next = await api.run(id, abort.signal)
        if (abort.signal.aborted || marker !== operation.current) return
        if (failures) setError(null)
        failures = 0
        setRun(next)
        if (next.report_available) {
          if (cache.current?.id === id) {
            setReport(cache.current.report)
          } else {
            const brief = await api.report(id, abort.signal)
            if (!abort.signal.aborted && marker === operation.current) {
              cache.current = { id, report: brief }
              setReport(brief)
            }
          }
        }
        if (busy(next)) timer = setTimeout(() => { void refresh(id) }, 650)
      } catch (problem) {
        if (abort.signal.aborted || aborted(problem) || marker !== operation.current) return
        if (problem instanceof ApiError && problem.status === 404) {
          sessionStorage.removeItem(KEY)
          setRunId(null)
          setRun(null)
          setReport(null)
        }
        setError(message(problem))
        if (!(problem instanceof ApiError && problem.status === 404) && ++failures <= 3) {
          timer = setTimeout(() => { void refresh(id) }, failures * 1200)
        }
      }
    }
    void refresh(runId)
    return () => { abort.abort(); clearTimeout(timer) }
  }, [runId, revision])

  async function mutate(action: () => Promise<Run>, fresh = false) {
    if (submitting.current) return false
    operation.current += 1
    submitting.current = true
    setPending(true)
    setError(null)
    try {
      const updated = await action()
      if (fresh) {
        setReport(null)
        cache.current = null
      }
      remember(updated)
      return true
    } catch (problem) {
      setError(message(problem))
      return false
    } finally {
      setRevision((number) => number + 1)
      submitting.current = false
      setPending(false)
    }
  }

  function upload(file: File) {
    if (file.size > 2_000_000) {
      setError('This report exceeds the 2 MB local upload limit.')
      return Promise.resolve(false)
    }
    return mutate(async () => api.importReport(await file.text()), true)
  }

  async function download(format: 'json' | 'md') {
    if (!runId || !report) return
    setError(null)
    try {
      const response = await api.download(runId, format)
      const url = URL.createObjectURL(await response.blob())
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `market-brief-${report.report_id}.${format}`
      anchor.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (problem) { setError(message(problem)) }
  }

  return {
    run, runId, report, capabilities, examples, error, connecting, pending,
    dismissError: () => setError(null),
    retry: () => {
      setError(null)
      if (!capabilities) setBootstrap((number) => number + 1)
      if (runId) setRevision((number) => number + 1)
    },
    start: (body: StartRequest) => mutate(() => api.start(body), true),
    resume: (answers: string[]) => run?.clarification
      ? mutate(() => api.resume(run.id, run.clarification!.revision, answers)) : Promise.resolve(false),
    cancel: () => run ? mutate(() => api.cancel(run.id)) : Promise.resolve(false),
    upload, download,
  }
}
