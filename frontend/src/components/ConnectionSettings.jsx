import { useEffect, useState } from 'react'
import { getConnection, isExtension, loadConnection, post, request, setConnection } from '../api'

export function ExtensionGate({ children }) {
  const [ready, setReady] = useState(!isExtension)
  const [connected, setConnected] = useState(!isExtension)
  const [error, setError] = useState(null)
  useEffect(() => {
    if (!isExtension) return
    loadConnection().then(settings => {
      setConnected(Boolean(settings.baseUrl && settings.accessKey)); setReady(true)
    }).catch(err => { setError(err.message); setReady(true) })
  }, [])
  if (!ready) return <p className="p-5">Loading assistant…</p>
  if (!connected) return <main className="p-4 min-w-[300px]">
    <h1 className="text-xl font-semibold text-slate-900 mb-4">Connect your assistant</h1>
    {error && <p role="alert">{error}</p>}
    <ConnectionSettings onConnected={() => setConnected(true)} />
  </main>
  return children
}

export default function ConnectionSettings({ onConnected = () => {} }) {
  const current = getConnection()
  const [baseUrl, setBaseUrl] = useState(current.baseUrl)
  const [accessKey, setAccessKey] = useState(current.accessKey)
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  const [accounts, setAccounts] = useState({})

  async function refreshAccounts() {
    try { setAccounts(await request('/auth/google/status')) } catch { /* connection form displays errors */ }
  }
  useEffect(() => {
    let cancelled = false
    if (current.baseUrl && current.accessKey) {
      request('/auth/google/status').then(data => { if (!cancelled) setAccounts(data) }).catch(() => {})
    }
    return () => { cancelled = true }
  }, [current.baseUrl, current.accessKey])

  async function save(event) {
    event.preventDefault()
    setBusy(true); setStatus('')
    const previous = { ...getConnection() }
    try {
      const parsed = new URL(baseUrl.trim())
      if (parsed.username || parsed.password || parsed.search || parsed.hash || !['', '/'].includes(parsed.pathname)) throw new Error('Enter only the backend origin, such as https://your-app.up.railway.app')
      if (parsed.protocol !== 'https:' && !(parsed.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(parsed.hostname))) throw new Error('Use HTTPS for a hosted backend')
      if (accessKey.trim().length < 32) throw new Error('Use the backend access key (at least 32 characters)')
      if (isExtension && !await chrome.permissions.request({ origins: [`${parsed.origin}/*`] })) throw new Error('Backend access was not granted')
      setConnection({ baseUrl: parsed.origin, accessKey: accessKey.trim() })
      await request('/tasks?limit=1')
      if (isExtension) {
        await chrome.storage.local.set({ backendUrl: parsed.origin })
        await chrome.storage.session.set({ accessKey: accessKey.trim() })
      }
      setStatus('Connected.'); await refreshAccounts(); onConnected()
    } catch (error) { setConnection(previous); setStatus(error.message) }
    finally { setBusy(false) }
  }

  async function connectGoogle(service) {
    setBusy(true); setStatus('')
    try {
      const { url } = await post(`/auth/google/${service}/start`)
      const parsed = new URL(url)
      if (parsed.origin !== 'https://accounts.google.com') throw new Error('Unexpected Google authorization URL')
      if (isExtension) await chrome.tabs.create({ url })
      else window.open(url, '_blank', 'noopener,noreferrer')
      setStatus('Complete Google consent in the new tab, then refresh the connection status.')
    } catch (error) { setStatus(error.message) }
    finally { setBusy(false) }
  }

  return <section className="flex flex-col gap-5 text-sm text-slate-700">
    <form onSubmit={save} className="flex flex-col gap-3">
      <label className="font-medium" htmlFor="backend-url">Backend URL</label>
      <input id="backend-url" type="url" required className="border border-slate-300 rounded-xl p-3" placeholder="https://your-app.up.railway.app"
        value={baseUrl} onChange={event => setBaseUrl(event.target.value)} />
      <label className="font-medium" htmlFor="access-key">Backend access key</label>
      <input id="access-key" type="password" required autoComplete="off" className="border border-slate-300 rounded-xl p-3"
        value={accessKey} onChange={event => setAccessKey(event.target.value)} />
      <p className="text-xs text-slate-500">Your access key stays in this browser session. Your Gemini key belongs on the backend.</p>
      <button disabled={busy} className="bg-slate-900 text-white rounded-xl p-3 disabled:opacity-50">{busy ? 'Connecting…' : 'Connect backend'}</button>
    </form>
    <p>When you run a command, relevant page content and form labels are sent to your backend and Gemini to complete it. Filled forms are submitted manually.</p>
    {current.baseUrl && current.accessKey && <section className="border-t border-slate-200 pt-4 flex flex-col gap-3">
      <h2 className="font-semibold">Google connections</h2>
      {['email', 'calendar'].map(service => <button key={service} disabled={busy} className="border border-slate-300 rounded-xl p-3 text-left disabled:opacity-50" onClick={() => connectGoogle(service)}>
        {accounts[service] ? 'Reconnect' : 'Connect'} {service === 'email' ? 'Gmail' : 'Google Calendar'}
      </button>)}
      <button className="text-blue-700 underline text-left" onClick={refreshAccounts}>Refresh connection status</button>
    </section>}
    {status && <p role="status" className="text-sm text-blue-700">{status}</p>}
  </section>
}
