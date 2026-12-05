import { useEffect, useState } from 'react'
import { getConnection, isExtension, post } from '../api'
import { ArrowIcon, SearchIcon } from './icons'

export default function CommandBar({ onTaskStarted }) {
  const [command, setCommand] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [selectedPage, setSelectedPage] = useState(null)

  useEffect(() => {
    if (!isExtension) return
    let cancelled = false
    chrome.storage.session.get('selectedTab').then(data => { if (!cancelled) setSelectedPage(data.selectedTab || null) })
    function changed(changes, area) {
      if (area === 'session' && changes.selectedTab) setSelectedPage(changes.selectedTab.newValue || null)
    }
    chrome.storage.onChanged.addListener(changed)
    return () => { cancelled = true; chrome.storage.onChanged.removeListener(changed) }
  }, [])

  async function handleSubmit(e) {
    e.preventDefault()
    const cmd = command.trim()
    if (!cmd) return

    setLoading(true)
    setError(null)

    try {
      const { clientId } = getConnection()
      let selectedTab
      if (isExtension) {
        selectedTab = (await chrome.storage.session.get('selectedTab')).selectedTab
        if (!selectedTab) throw new Error('Click the extension toolbar icon on the page you want to use')
      }
      const { task_id } = await post('/command', { command: cmd, ...(clientId ? { client_id: clientId } : {}) })
      if (isExtension) {
        const { taskTabs = {} } = await chrome.storage.session.get('taskTabs')
        await chrome.storage.session.set({ taskTabs: { ...taskTabs, [task_id]: selectedTab.id } })
      }
      onTaskStarted(task_id, cmd, clientId)
      setCommand('')
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-2">
      <label htmlFor="command" className="text-xs font-semibold uppercase tracking-wide text-slate-400">Command</label>
      <div className="flex flex-col sm:flex-row gap-2">
        <div className="relative flex-1">
          <SearchIcon className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
          <input
            id="command"
            type="text"
            value={command}
            onChange={e => setCommand(e.target.value)}
            placeholder="e.g. fill the form at ... with my details"
            disabled={loading}
            className="w-full bg-slate-50 border border-slate-200 rounded-full pl-11 pr-4 py-3 text-sm text-slate-700 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-400 disabled:opacity-50"
          />
        </div>
        <button
          type="submit"
          disabled={loading || !command.trim()}
          className="inline-flex items-center justify-center gap-1.5 px-6 py-3 bg-slate-900 hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-semibold rounded-full shadow-sm shadow-slate-900/20 transition-colors"
        >
          {loading ? 'Queuing…' : 'Run'}
          {!loading && <ArrowIcon className="w-4 h-4" />}
        </button>
      </div>
      {isExtension && <p className="text-xs text-slate-500 break-words">{selectedPage
        ? `Selected page: ${selectedPage.title || selectedPage.url}`
        : 'Open a webpage and click the extension toolbar icon to select it.'}</p>}
      {error && <p className="text-red-500 text-xs">{error}</p>}
    </form>
  )
}
