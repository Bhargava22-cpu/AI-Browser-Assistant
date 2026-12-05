import { useCallback, useEffect, useState } from 'react'
import { fromSnapshot, isExtension, request } from './api'
import ConnectionSettings from './components/ConnectionSettings'
import useBrowserBridge from './hooks/useBrowserBridge'
import CommandBar from './components/CommandBar'
import ActivityLog from './components/ActivityLog'
import ProfileSettings from './components/ProfileSettings'
import { CalendarIcon, FormIcon, MailIcon, SearchIcon, SparkleIcon } from './components/icons'

const TABS = [
  { key: 'agent', label: 'Agent' },
  { key: 'profile', label: 'Profile' },
  ...(isExtension ? [{ key: 'connection', label: 'Connection' }] : []),
]

const CAPABILITIES = [
  { icon: FormIcon, label: 'Fills forms' },
  { icon: MailIcon, label: 'Drafts emails' },
  { icon: CalendarIcon, label: 'Schedules events' },
  { icon: SearchIcon, label: 'Reads pages' },
]

export default function App() {
  const [tab, setTab] = useState('agent')
  const [tasks, setTasks] = useState([])
  const [historyError, setHistoryError] = useState(null)

  useEffect(() => {
    let cancelled = false
    request('/tasks').then(history => {
      if (cancelled) return
      setTasks(current => {
        const known = new Set(current.map(task => task.taskId))
        return [...current, ...history.filter(task => !known.has(task.task_id)).map(fromSnapshot)]
      })
    }).catch(error => { if (!cancelled) setHistoryError(error.message) })
    return () => { cancelled = true }
  }, [])

  const bridgeError = useBrowserBridge(tasks)

  function addTask(taskId, command, browserClientId) {
    setTasks(prev => [{ taskId, command, status: 'pending', events: [], live: true, browserClientId }, ...prev])
  }

  const updateTask = useCallback((taskId, patch) => {
    setTasks(prev => prev.map(task => {
      if (task.taskId !== taskId) return task
      const changes = typeof patch === 'function' ? patch(task) : patch
      // A status snapshot may race a newer WebSocket event. Keep both by ID.
      if (changes.events) {
        changes.events = [...new Map([...task.events, ...changes.events].map(event => [event.id, event])).values()]
          .sort((a, b) => a.id - b.id)
      }
      return { ...task, ...changes }
    }))
  }, [])

  return (
    <div className="min-h-screen bg-gradient-to-b from-[#eef2fb] via-[#e9edfb] to-[#dde4f7]">
      <div className="max-w-3xl mx-auto px-4 py-6 flex flex-col gap-5">
        <header className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 px-6 py-7 shadow-lg shadow-indigo-950/20">
          <div className="pointer-events-none absolute -top-16 -right-16 w-56 h-56 rounded-full bg-blue-500/20 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-20 -left-10 w-48 h-48 rounded-full bg-violet-500/10 blur-3xl" />

          <div className="relative flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-2xl bg-gradient-to-br from-blue-500 to-violet-600 text-white flex items-center justify-center shadow-md shadow-blue-900/40 shrink-0">
                <SparkleIcon className="w-6 h-6" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-white leading-tight">AI Browser Agent</h1>
                <p className="text-xs text-slate-400">Forms, email, and calendar assistance</p>
              </div>
            </div>

            <nav className="flex items-center gap-1 bg-white/10 backdrop-blur rounded-full p-1">
              {TABS.map(t => (
                <button
                  key={t.key}
                  onClick={() => setTab(t.key)}
                  className={`px-4 py-1.5 text-sm font-medium rounded-full transition-colors ${
                    tab === t.key
                      ? 'bg-white text-slate-900 shadow-sm'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </nav>
          </div>

          <p className="relative mt-5 max-w-md text-sm text-slate-300 leading-relaxed">
            Prepare forms, emails, and calendar events from one command.
            Review email and event drafts here; submit filled forms manually in the browser.
          </p>

          <div className="relative mt-4 flex flex-wrap gap-2">
            {CAPABILITIES.map(({ icon: Icon, label }) => (
              <span
                key={label}
                className="inline-flex items-center gap-1.5 rounded-full bg-white/10 text-slate-200 text-xs font-medium px-3 py-1.5"
              >
                <Icon className="w-3.5 h-3.5" />
                {label}
              </span>
            ))}
          </div>
        </header>

        <main className="flex flex-col gap-5">
          {bridgeError && <p role="alert" className="text-sm text-red-600">Browser connection: {bridgeError}</p>}
          {tab === 'connection' && <section className="bg-white rounded-3xl p-5"><ConnectionSettings /></section>}
          {tab === 'agent' && (
            <>
              <section className="bg-white rounded-3xl shadow-sm shadow-slate-200 p-5">
                <CommandBar onTaskStarted={addTask} />
              </section>
              {historyError && <p role="alert" className="text-sm text-red-600">Could not load history: {historyError}</p>}
              <ActivityLog tasks={tasks} onTaskUpdate={updateTask} />
            </>
          )}
          {tab === 'profile' && (
            <section className="bg-white rounded-3xl shadow-sm shadow-slate-200 p-5">
              <ProfileSettings />
            </section>
          )}
        </main>
      </div>
    </div>
  )
}
