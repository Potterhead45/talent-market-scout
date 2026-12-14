import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs'
import { Agent, request } from 'node:http'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { chromium } from '../frontend/node_modules/playwright/index.mjs'

const name = 'scout-render-preflight'
const hostname = 'scout-preflight.onrender.com'
const origin = `https://${hostname}`
const port = 10000
const memoryLimit = 512 * 1024 ** 2
const output = process.env.SCOUT_PREFLIGHT_REPORT
assert(output, 'Set SCOUT_PREFLIGHT_REPORT to an aggregate report path')
const agent = new Agent({ keepAlive: true, maxSockets: 16 })
const report = { outcome: 'failed', limits: {}, stages: {}, checks: {}, browserExternalRequests: 0 }
const docker = (...args) => execFileSync('docker', args, { encoding: 'utf8', timeout: 30000 }).trim()
const state = () => JSON.parse(docker('container', 'inspect', name))[0]
const scalar = path => Number(readFileSync(path, 'utf8').trim())
const counters = path => Object.fromEntries(readFileSync(path, 'utf8').trim().split('\n').map(line => {
  const [key, count] = line.split(/\s+/)
  return [key, Number(count)]
}))
const elapsed = start => +(performance.now() - start).toFixed(1)

let address, cgroup, browser, sampler, phase
let networkCreated = false
let containerStarted = false

function sample(label = phase) {
  if (!cgroup || !label) return
  const bucket = report.stages[label] ??= { samples: 0, sampledPeakBytes: 0 }
  bucket.sampledPeakBytes = Math.max(bucket.sampledPeakBytes, scalar(join(cgroup, 'memory.current')))
  bucket.samples++
}

async function observe(label, activity) {
  phase = label
  const start = performance.now()
  sample()
  try {
    return await activity()
  } finally {
    sample()
    report.stages[label].durationMs = elapsed(start)
    phase = undefined
  }
}

function tunnel(path, { method = 'GET', body, headers = {}, ip = '192.0.2.1' } = {}) {
  return new Promise((resolve, reject) => {
    const outgoing = request({ hostname: address, port, path, method, agent, headers: {
      'cf-connecting-ip': ip, 'x-forwarded-proto': 'https', ...headers, host: headers.host ?? hostname,
    } }, incoming => {
      const chunks = []
      incoming.on('data', chunk => chunks.push(chunk))
      incoming.on('error', reject)
      incoming.on('end', () => {
        const responseHeaders = Object.fromEntries(Object.entries(incoming.headers)
          .filter(([key]) => !['connection', 'transfer-encoding', 'keep-alive'].includes(key))
          .map(([key, value]) => [key, Array.isArray(value) ? value.join('\n') : value]))
        resolve({ status: incoming.statusCode, headers: responseHeaders, body: Buffer.concat(chunks) })
      })
    })
    outgoing.on('error', reject)
    outgoing.setTimeout(12000, () => outgoing.destroy(new Error('Container request exceeded 12 seconds')))
    outgoing.end(body)
  })
}

const json = response => JSON.parse(response.body)
const status = (response, expected, label) => assert.equal(response.status, expected, label)

function session(ip, existingCookie) {
  let cookie = existingCookie
  return async (path, { method = 'GET', data, headers: extra } = {}) => {
    const headers = { origin, ...extra }
    if (headers.origin == null) delete headers.origin
    if (cookie) headers.cookie = cookie
    const body = data === undefined ? undefined : JSON.stringify(data)
    if (body !== undefined) headers['content-type'] = 'application/json'
    const response = await tunnel(path, { method, body, headers, ip })
    if ('set-cookie' in response.headers) cookie = response.headers['set-cookie'].split(';')[0]
    return response
  }
}

async function boundedRequest(client, path, options) {
  const deadline = performance.now() + 145000
  while (performance.now() < deadline) {
    const reply = await client(path, options)
    if (reply.status !== 429 || json(reply).error.code !== 'rate_limited') return reply
    const retry = Number(reply.headers['retry-after'])
    assert(retry > 0 && retry <= 60 && performance.now() + retry * 1000 < deadline)
    await delay(retry * 1000 + 150)
  }
  throw new Error('Request did not clear the rate window in time')
}

async function startRun(client, requestText) {
  const response = await boundedRequest(client, '/api/runs', { method: 'POST', data: { request: requestText } })
  status(response, 202, 'Synthetic run start')
  return json(response).id
}

async function waitForRun(client, id, wanted, recordReport = false) {
  const deadline = performance.now() + 65000
  while (performance.now() < deadline) {
    const response = await client(`/api/runs/${id}`)
    status(response, 200, 'Owned run polling')
    const state = json(response)
    assert.notEqual(state.status, 'failed', 'Synthetic research failed')
    if (recordReport && state.status === 'generating_report') sample('reportGenerationObserved')
    if (wanted.includes(state.status)) {
      if (recordReport) {
        assert(state.events.some(event => event.stage === 'rendering' && event.state === 'finished'))
        report.checks.reportRenderingEvents = true
      }
      return state
    }
    await delay(200)
  }
  throw new Error('Run did not reach its expected state within 65 seconds')
}

const completed = ['completed', 'completed_with_limitations']

async function testBrowser() {
  browser = await chromium.launch()
  const context = await browser.newContext({ acceptDownloads: true })
  const problems = []
  await context.route('**/*', async route => {
    const source = route.request()
    const url = new URL(source.url())
    if (url.origin !== origin) {
      report.browserExternalRequests++
      await route.abort()
      return
    }
    // Browser sees the exact HTTPS origin. Only the simulated ingress speaks HTTP to Docker.
    const { host: _host, ...headers } = await source.allHeaders()
    await route.fulfill(await tunnel(url.pathname + url.search, {
      method: source.method(), body: source.postDataBuffer() ?? undefined, headers,
    }))
  })
  const page = await context.newPage()
  page.setDefaultTimeout(70000)
  page.on('pageerror', error => problems.push(error.message))
  page.on('console', message => { if (message.type() === 'error') problems.push(message.text()) })
  const home = await page.goto(origin)
  assert(home.ok())
  assert((await home.headerValue('content-security-policy')).includes("script-src 'self'"))
  await page.getByRole('heading', { name: 'New research', exact: true }).waitFor()

  async function submit(requestText) {
    await page.getByLabel('What are you hiring for?').fill(requestText)
    const started = page.waitForResponse(response => response.url() === `${origin}/api/runs` && response.status() === 202)
    await page.getByRole('button', { name: 'Start research', exact: true }).click()
    return (await (await started).json()).id
  }

  async function ownerCookie() {
    const cookie = (await context.cookies(origin)).find(cookie => cookie.name.startsWith('__Host-'))
    assert(cookie?.secure && cookie.httpOnly && cookie.sameSite === 'Strict' && cookie.path === '/')
    return `${cookie.name}=${cookie.value}`
  }

  async function brief() {
    await page.getByRole('button', { name: 'Open market brief' }).click()
    await page.getByText('Synthetic demo', { exact: true }).waitFor()
  }

  let owner, primaryCookie, bangalore
  await observe('bangaloreAndReportGeneration', async () => {
    bangalore = await submit('Data Analyst, Bangalore')
    primaryCookie = await ownerCookie()
    owner = session('192.0.2.8', primaryCookie)
    await waitForRun(owner, bangalore, completed, true)
    await brief()
    for (const [label, extension] of [['JSON', '.json'], ['Markdown', '.md']]) {
      const download = page.waitForEvent('download')
      await page.getByRole('button', { name: label, exact: true }).click()
      assert((await download).suggestedFilename().endsWith(extension))
    }
  })
  report.checks.bangaloreAndBrowserDownloads = true

  let texas, clarification
  await observe('texasClarification', async () => {
    await page.getByRole('button', { name: 'New research', exact: true }).click()
    texas = await submit('Engineer, Texas')
    clarification = (await waitForRun(owner, texas, ['awaiting_clarification'])).clarification
    assert(clarification.questions.length > 0)
    await page.getByRole('heading', { name: 'Research clarification' }).waitFor()
    assert.equal(await page.evaluate(() => sessionStorage.getItem('scout.currentRun')), texas)
    await page.reload()
    await page.getByRole('heading', { name: 'Research clarification' }).waitFor()
    assert.equal(await page.evaluate(() => sessionStorage.getItem('scout.currentRun')), texas)
    assert.equal(json(await owner(`/api/runs/${texas}`)).clarification.revision, clarification.revision)
  })
  await observe('texasResumeAndReportGeneration', async () => {
    await page.getByRole('button', { name: 'Mechanical Engineer', exact: true }).click()
    await page.getByRole('button', { name: 'Continue research', exact: true }).click()
    const finished = await waitForRun(owner, texas, completed, true)
    assert.equal(finished.id, texas)
    await brief()
    await page.getByRole('heading', { name: 'Mechanical Engineer', exact: true }).waitFor()
    const payload = json(await owner(`/api/runs/${texas}/report.json`))
    assert.equal(payload.data_origin, 'synthetic')
    assert(payload.run_notes.source.clarification_history.some(entry => entry.answers.includes('Mechanical Engineer')))
  })
  assert.deepEqual(problems, [])
  report.checks.texasRefreshAndResume = true
  await context.close()
  return { primaryCookie, bangalore, texas }
}

async function testSecurity({ bangalore, texas }) {
  const badForeign = await tunnel('/api/health', { headers: { host: 'foreign.example' }, ip: '192.0.2.9' })
  status(badForeign, 400, 'Untrusted host foreign.example')
  assert.equal(badForeign.body.toString('utf8'), 'Invalid host header')
  const badPort = await tunnel('/api/health', { headers: { host: `${hostname}:8000` }, ip: '192.0.2.9' })
  status(badPort, 400, `Untrusted host ${hostname}:8000`)
  assert.equal(json(badPort).error.code, 'invalid_host')
  report.checks.trustedHostValidation = true

  const anonymous = session('192.0.2.9')
  for (const suffix of ['/report', '/report.json', '/report.md']) {
    status(await anonymous(`/api/runs/${bangalore}${suffix}`), 404, 'Unauthenticated report access')
  }

  const secondSession = session('192.0.2.9')
  status(await secondSession('/api/capabilities'), 200, 'Second session bootstrap')
  for (const debugPath of ['/docs', '/redoc', '/openapi.json']) {
    status(await secondSession(debugPath), 404, `Disabled debug endpoint ${debugPath}`)
  }
  report.checks.debugEndpointsDisabled = true
  for (const id of [bangalore, texas]) {
    for (const suffix of ['', '/events', '/report', '/report.json', '/report.md']) {
      status(await secondSession(`/api/runs/${id}${suffix}`), 404, 'Cross-session access')
    }
  }
  const denied = await secondSession('/api/runs', { method: 'POST', data: { request: 'Data Analyst, Bangalore', mode: 'live' } })
  status(denied, 403, 'Live denial')
  assert.equal(json(denied).error.code, 'live_disabled')
  const imported = await secondSession('/api/reports/import', { method: 'POST', data: {} })
  status(imported, 404, 'Public import denial')
  assert.equal(json(imported).error.code, 'import_disabled')
  report.checks.crossSessionLiveAndImportDenials = true

  let limited = false
  for (let i = 0; i < 11; i++) {
    const request = session('192.0.2.11')
    const response = await request('/api/runs', { method: 'POST', data: {},
      headers: { 'x-forwarded-for': `198.51.100.${i + 1}` } })
    if (response.status === 429) {
      assert.equal(json(response).error.code, 'rate_limited')
      assert(Number(response.headers['retry-after']) > 0)
      limited = true
      break
    }
    status(response, 422, 'Invalid request preceding per-client throttle')
  }
  assert(limited, 'Resetting cookies and changing X-Forwarded-For bypassed per-client throttling')
  status(await session('192.0.2.12')('/api/runs', { method: 'POST', data: {} }), 422, 'Independent client rate bucket')
  report.checks.perClientThrottling = true
}

async function stress({ bangalore, primaryCookie }) {
  await observe('concurrentRequests', async () => {
    await Promise.all([
      (async () => {
        const client = session('192.0.2.20')
        await waitForRun(client, await startRun(client, 'Data Analyst, Bangalore'), completed, true)
      })(),
      ...Array.from({ length: 12 }, async (_, i) => {
        const client = session(`192.0.2.${30 + i}`, primaryCookie)
        for (let round = 0; round < 6; round++) {
          for (const format of ['json', 'md']) {
            const response = await boundedRequest(client, `/api/runs/${bangalore}/report.${format}`)
            status(response, 200, 'Concurrent report download')
            assert(response.headers['content-disposition'].startsWith('attachment;'))
          }
        }
      }),
    ])
  })
  report.checks.concurrentDownloads = 144
  await observe('maximumRetainedRuns', async () => {
    for (let index = 0; index < 13; index++) {
      const client = session(`192.0.2.${60 + index}`)
      const pause = index >= 11
      const run = await startRun(client, pause ? 'Engineer, Texas' : 'Data Analyst, Bangalore')
      await waitForRun(client, run, pause ? ['awaiting_clarification'] : completed, !pause)
    }
    const overflow = await boundedRequest(session('192.0.2.90'), '/api/runs', { method: 'POST', data: { request: 'Data Analyst, Bangalore' } })
    status(overflow, 429, 'Seventeenth retained run')
    assert.equal(json(overflow).error.code, 'capacity')
  })
  report.checks.retainedRuns = { total: 16, finishedReports: 14, pausedRuns: 2, overflowRejected: true }
}

async function main() {
  const totalStart = performance.now()
  docker('network', 'create', '--internal', name)
  networkCreated = true
  const start = performance.now()
  docker('run', '--detach', '--name', name, '--network', name, '--restart', 'no',
    '--memory', '512m', '--memory-swap', '512m', '--cpus', '0.1',
    '--env', `PORT=${port}`, '--env', `RENDER_EXTERNAL_HOSTNAME=${hostname}`,
    '--env', `RENDER_EXTERNAL_URL=${origin}`, 'scout-render-preflight')
  containerStarted = true
  const initial = state()
  assert.deepEqual(Object.keys(initial.NetworkSettings.Networks), [name])
  assert.equal(JSON.parse(docker('network', 'inspect', name))[0].Internal, true)
  assert(Object.keys(initial.HostConfig.PortBindings ?? {}).length === 0)
  assert(!initial.Config.Env.some(entry => /^(GROQ|JOOBLE|LANGSMITH|LANGCHAIN|WEB_)/i.test(entry)))
  assert.deepEqual([initial.Path, ...initial.Args], ['python', '-m', 'scripts.serve_render'])
  address = initial.NetworkSettings.Networks[name].IPAddress
  const control = readFileSync(`/proc/${initial.State.Pid}/cgroup`, 'utf8').split('\n').find(line => line.startsWith('0::'))
  assert(control, 'Expected a cgroup v2 container')
  cgroup = join('/sys/fs/cgroup', control.slice(3))
  const [quota, period] = readFileSync(join(cgroup, 'cpu.max'), 'utf8').trim().split(/\s+/).map(Number)
  report.limits = { cpu: quota / period, memoryBytes: scalar(join(cgroup, 'memory.max')),
    swapBytes: scalar(join(cgroup, 'memory.swap.max')) }
  assert.deepEqual(report.limits, { cpu: 0.1, memoryBytes: memoryLimit, swapBytes: 0 })
  phase = 'startup'
  sampler = setInterval(() => {
    try { sample() } catch { /* final inspection captures unexpected termination */ }
  }, 40)
  let healthy = false
  const cutoff = performance.now() + 75000
  while (!healthy && performance.now() < cutoff) {
    try { healthy = json(await tunnel('/api/health')).status === 'ok' } catch { /* app starting */ }
    if (!healthy) await delay(150)
  }
  assert(healthy, 'Container readiness failed')
  sample()
  report.stages.startup.durationMs = elapsed(start)
  report.stages.startup.kernelPeakBytes = scalar(join(cgroup, 'memory.peak'))
  const tasks = docker('top', name, '-eo', 'pid,comm').split('\n').slice(1)
  assert.equal(tasks.length, 1, 'The production launcher must run one application process')
  report.checks.appProcesses = tasks.length
  report.checks.initialHealth = true
  report.checks.internalNetworkWithoutPublishedPorts = true
  phase = undefined
  const observed = await testBrowser()
  await testSecurity(observed)
  await stress(observed)
  for (const badOrigin of [`http://${hostname}`, 'https://elsewhere.example', null]) {
    const foreign = await boundedRequest(session('192.0.2.91'), '/api/runs', {
      method: 'POST', data: {}, headers: { origin: badOrigin },
    })
    status(foreign, 403, `Rejected origin ${badOrigin ?? 'missing'}`)
    assert.equal(json(foreign).error.code, 'invalid_origin')
    assert(!('access-control-allow-origin' in foreign.headers))
  }
  report.checks.httpsOriginValidation = true
  assert.equal(json(await tunnel('/api/health')).status, 'ok')
  report.checks.finalHealth = true
  report.checks.browserExternalRequestsBlocked = report.browserExternalRequests
  assert.equal(report.browserExternalRequests, 0)
  if (!report.stages.reportGenerationObserved) {
    report.stages.reportGenerationEnclosingPeak = {
      sampleNote: 'Report phases completed between API snapshots. This bounds them by their enclosing workload peaks.',
      sampledPeakBytes: Math.max(report.stages.bangaloreAndReportGeneration.sampledPeakBytes,
        report.stages.texasResumeAndReportGeneration.sampledPeakBytes, report.stages.maximumRetainedRuns.sampledPeakBytes),
    }
  }
  const final = state()
  report.container = { restartCount: final.RestartCount, oomKilled: final.State.OOMKilled,
    runningAfterStress: final.State.Running, memoryEvents: counters(join(cgroup, 'memory.events')),
    cpuStats: counters(join(cgroup, 'cpu.stat')), kernelPeakBytes: scalar(join(cgroup, 'memory.peak')) }
  assert(final.State.Running && !final.State.OOMKilled && final.RestartCount === 0)
  assert.equal(report.container.memoryEvents.oom, 0)
  assert.equal(report.container.memoryEvents.oom_kill, 0)
  assert.equal(report.container.memoryEvents.max, 0)
  assert(report.container.kernelPeakBytes < memoryLimit)
  report.durationMs = elapsed(totalStart)
  report.outcome = 'passed'
}

try {
  await main()
} finally {
  if (sampler) clearInterval(sampler)
  if (containerStarted && report.outcome !== 'passed') {
    try {
      const failed = state()
      report.container = { restartCount: failed.RestartCount, oomKilled: failed.State.OOMKilled,
        runningAfterStress: failed.State.Running, exitCode: failed.State.ExitCode }
      if (cgroup) {
        report.container.memoryEvents = counters(join(cgroup, 'memory.events'))
        report.container.kernelPeakBytes = scalar(join(cgroup, 'memory.peak'))
      }
    } catch { /* Best-effort diagnostics for failed startup or a removed cgroup. */ }
  }
  const summary = JSON.stringify(report, null, 2) + '\n'
  writeFileSync(output, summary)
  if (process.env.GITHUB_STEP_SUMMARY) {
    appendFileSync(process.env.GITHUB_STEP_SUMMARY, `## Render-equivalent Docker preflight\n\n\`\`\`json\n${summary}\`\`\`\n`)
  }
  try {
    await browser?.close()
    agent.destroy()
  } finally {
    try {
      if (containerStarted) docker('container', 'rm', '--force', name)
    } finally {
      if (networkCreated) docker('network', 'rm', name)
    }
  }
}
