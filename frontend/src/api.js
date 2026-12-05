export const isExtension = Boolean(globalThis.chrome?.runtime?.id)
let connection = { baseUrl: '', accessKey: '', clientId: null }

export function getConnection() { return connection }
export function setConnection(settings) { connection = { ...connection, ...settings } }

export async function loadConnection() {
  if (!isExtension) return connection
  const local = await chrome.storage.local.get('backendUrl')
  const session = await chrome.storage.session.get(['accessKey', 'clientId'])
  const clientId = session.clientId || crypto.randomUUID()
  await chrome.storage.session.set({ clientId })
  setConnection({ baseUrl: local.backendUrl || '', accessKey: session.accessKey || '', clientId })
  return connection
}

export async function request(path, options = {}) {
  const headers = new Headers(options.headers)
  if (connection.accessKey) headers.set('Authorization', `Bearer ${connection.accessKey}`)
  const response = await fetch(`${connection.baseUrl}${path}`, { ...options, headers, credentials: 'omit' })
  let data
  try { data = await response.json() } catch { throw new Error(`Backend returned an invalid response (${response.status})`) }
  if (!response.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${response.status})`)
    error.status = response.status
    throw error
  }
  return data
}

export function post(path, data) {
  return request(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    ...(data === undefined ? {} : { body: JSON.stringify(data) }),
  })
}

export async function socketUrl(taskId, cursor) {
  const { ticket } = await post('/auth/socket-ticket', { task_id: taskId })
  const url = new URL(`${connection.baseUrl || location.origin}/ws/${taskId}`)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  url.searchParams.set('ticket', ticket)
  url.searchParams.set('after', cursor)
  return url.href
}

export function fromSnapshot(task) {
  return {
    taskId: task.task_id, command: task.command, status: task.status,
    events: task.events, error: task.error, browserClientId: task.browser_client_id,
    live: ['pending', 'running'].includes(task.status),
  }
}
