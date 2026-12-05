import { useEffect, useState } from 'react'
import { fromSnapshot, post, request } from '../api'

const panel = 'rounded-2xl border border-amber-200 bg-amber-50/60 p-4 flex flex-col gap-3'
const button = 'rounded-lg bg-slate-900 text-white px-4 py-2 text-xs font-semibold disabled:opacity-50'

export default function DraftCard({ module, draftId, taskId, onTaskUpdate }) {
  const endpoint = `/${module}/drafts/${draftId}`
  const [draft, setDraft] = useState(null)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    let timer
    async function load() {
      try {
        const data = await request(endpoint)
        if (!cancelled) {
          setDraft(data)
          if (['processing', 'revising'].includes(data.status)) timer = setTimeout(load, 1000)
        }
      } catch (err) { if (!cancelled) setError(err.message) }
    }
    load()
    return () => { cancelled = true; clearTimeout(timer) }
  }, [endpoint, busy])

  async function act(action) {
    setBusy(true)
    setError(null)
    try {
      const data = await post(`${endpoint}/${action}`, action === 'revise' ? { feedback } : undefined)
      setDraft(data)
      if (action === 'revise') setFeedback('')
      onTaskUpdate(taskId, fromSnapshot(await request(`/status/${taskId}`)))
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  const pending = draft?.status === 'pending_confirmation'
  return (
    <section className={panel} aria-label={`${module} draft`}>
      <h3 className="text-sm font-semibold text-amber-800">{module === 'email' ? 'Email draft' : 'Calendar event draft'}</h3>
      {!draft && !error && <p className="text-sm text-slate-500">Loading draft…</p>}
      {draft && <>
        {module === 'email' ? <>
          <p className="text-sm text-slate-700"><strong>To:</strong> {draft.to_email}</p>
          <p className="text-sm text-slate-700"><strong>Subject:</strong> {draft.subject}</p>
          <p className="text-sm whitespace-pre-wrap text-slate-600">{draft.body}</p>
        </> : <>
          <p className="text-sm font-medium text-slate-700">{draft.title}</p>
          <p className="text-sm text-slate-600">{draft.start} → {draft.end} ({draft.timezone})</p>
          {draft.recurrence && <p className="text-xs text-slate-500">Repeats: {draft.recurrence}</p>}
          {!!draft.attendees?.length && <p className="text-sm text-slate-600">Invitees: {draft.attendees.join(', ')}</p>}
          {draft.description && <p className="text-sm whitespace-pre-wrap text-slate-600">{draft.description}</p>}
        </>}
        <p className="text-xs text-slate-500">{draft.status.replaceAll('_', ' ')}</p>
        {pending && <>
          <div className="flex gap-2">
            <button className={button} disabled={busy} onClick={() => act(module === 'email' ? 'send' : 'confirm')}>
              {busy ? 'Working…' : module === 'email' ? 'Send email' : 'Create event'}
            </button>
            <button className={button} disabled={busy} onClick={() => act('discard')}>Discard</button>
          </div>
          {module === 'email' && <form className="flex gap-2" onSubmit={event => { event.preventDefault(); act('revise') }}>
            <input className="min-w-0 flex-1 border border-amber-200 bg-white rounded-lg p-2 text-sm" aria-label="Revision feedback"
              placeholder="Suggest changes…" value={feedback} onChange={event => setFeedback(event.target.value)} />
            <button className={button} disabled={busy || !feedback.trim()}>Revise</button>
          </form>}
        </>}
        {draft.error && <p role="alert" className="text-sm text-red-600">{draft.error}</p>}
      </>}
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
    </section>
  )
}
