import { useState } from 'react'
import { fromSnapshot, post } from '../api'

export default function QuestionCard({ taskId, question, onTaskUpdate }) {
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function reply(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onTaskUpdate(taskId, fromSnapshot(await post(`/tasks/${taskId}/reply`, { message: answer })))
      setAnswer('')
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  return <form onSubmit={reply} className="rounded-2xl border border-amber-200 bg-amber-50 p-4 flex flex-col gap-3">
    <label htmlFor={`answer-${taskId}`} className="text-sm text-amber-900">{question}</label>
    <div className="flex gap-2">
      <input id={`answer-${taskId}`} className="min-w-0 flex-1 border border-amber-200 rounded-lg p-2 text-sm" value={answer}
        onChange={event => setAnswer(event.target.value)} disabled={busy} />
      <button disabled={busy || !answer.trim()} className="px-4 py-2 bg-slate-900 text-white text-sm rounded-lg disabled:opacity-50">
        {busy ? 'Continuing…' : 'Reply'}
      </button>
    </div>
    <button type="button" disabled={busy} className="text-xs text-slate-500 underline self-start" onClick={async () => {
      setBusy(true)
      try { onTaskUpdate(taskId, fromSnapshot(await post(`/tasks/${taskId}/cancel`))) }
      catch (err) { setError(err.message) }
      finally { setBusy(false) }
    }}>Cancel workflow</button>
    {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
  </form>
}
