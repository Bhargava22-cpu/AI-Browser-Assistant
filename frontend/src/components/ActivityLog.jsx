import DraftCard from './DraftCard'
import QuestionCard from './QuestionCard'
import useTaskStream from '../hooks/useTaskStream'

const COLORS = {
  completed: 'bg-emerald-50 text-emerald-700', failed: 'bg-red-50 text-red-600',
  running: 'bg-blue-50 text-blue-700',
}

function TaskCard({ task, onTaskUpdate }) {
  useTaskStream(task, onTaskUpdate)
  const question = task.events.filter(event => event.type === 'input_required').at(-1)
  return <article className="bg-white rounded-3xl shadow-sm p-5 flex flex-col gap-3">
    <div className="flex items-start justify-between gap-3">
      <h2 className="text-sm font-semibold text-slate-700">{task.command}</h2>
      <span className={`shrink-0 text-xs rounded-full px-3 py-1 ${COLORS[task.status] || 'bg-amber-50 text-amber-700'}`}>
        {task.status.replaceAll('_', ' ')}
      </span>
    </div>
    <div className="flex flex-col gap-3 max-h-[36rem] overflow-y-auto" aria-live="polite">
      {task.events.map(event => {
        const data = event.data || {}
        if (event.type === 'draft_ready') return <DraftCard key={event.id} module={data.module} draftId={data.draft_id}
          taskId={task.taskId} onTaskUpdate={onTaskUpdate} />
        if (event.type === 'input_required') return event.id === question.id && task.status === 'awaiting_input'
          ? <QuestionCard key={event.id} taskId={task.taskId} question={event.content} onTaskUpdate={onTaskUpdate} />
          : <p key={event.id} className="text-xs text-slate-400">{event.content}</p>
        if (event.type === 'form_result') return <section key={event.id} className="border border-slate-200 rounded-xl p-3 text-sm text-slate-600">
          <p>{event.content}</p>
          {data.fields?.map((field, index) => <p key={index} className={field.success ? 'text-emerald-700' : 'text-red-600'}>
            {field.label}: {field.success ? 'filled' : field.error || 'failed'}
          </p>)}
          {data.upload?.attempted && <p>Resume: {data.upload.success ? 'uploaded' : data.upload.error || 'upload failed'}</p>}
          {data.warnings?.map((warning, index) => <p key={index} className="text-amber-700">{warning}</p>)}
          {data.preview_url && <a href={data.preview_url} target="_blank" rel="noreferrer" className="text-blue-600 underline">View form preview</a>}
        </section>
        if (event.type === 'status_changed') return null
        return <p key={event.id} className={`text-sm whitespace-pre-wrap break-words ${event.type === 'error' ? 'text-red-600' : 'text-slate-600'}`}>
          {data.source && <span className="text-xs font-medium text-slate-400 mr-2">{data.source}</span>}{event.content}
        </p>
      })}
    </div>
    {task.live && <p className="text-xs text-slate-400 animate-pulse">Working…</p>}
    {task.connectionError && <p className="text-xs text-amber-700">{task.connectionError}</p>}
    {task.error && <p role="alert" className="text-sm text-red-600">{task.error}</p>}
  </article>
}

export default function ActivityLog({ tasks, onTaskUpdate }) {
  if (!tasks.length) return <div className="bg-white rounded-3xl p-12 text-center text-sm text-slate-400">No tasks yet. Run a command above.</div>
  return <section className="flex flex-col gap-3">
    <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Activity</h2>
    {tasks.map(task => <TaskCard key={task.taskId} task={task} onTaskUpdate={onTaskUpdate} />)}
  </section>
}
