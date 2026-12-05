import { useEffect } from 'react'
import { socketUrl } from '../api'

export default function useTaskStream(task, onTaskUpdate) {
  useEffect(() => {
    if (!task.live) return
    let cancelled = false
    let finished = false
    let socket
    let timer
    let cursor = Math.max(0, ...task.events.map(event => event.id))

    async function connect() {
      if (cancelled) return
      let url
      try { url = await socketUrl(task.taskId, cursor) }
      catch (error) {
        if (!cancelled) {
          onTaskUpdate(task.taskId, { connectionError: error.message })
          timer = setTimeout(connect, 2000)
        }
        return
      }
      if (cancelled) return
      socket = new WebSocket(url)
      socket.onopen = () => {
        if (!cancelled) onTaskUpdate(task.taskId, { connectionError: null })
      }
      socket.onmessage = ({ data }) => {
        if (cancelled) return
        let message
        try { message = JSON.parse(data) } catch { return }
        if (message.id) {
          cursor = Math.max(cursor, message.id)
          onTaskUpdate(task.taskId, current => ({
            events: current.events.some(event => event.id === message.id)
              ? current.events : [...current.events, message].sort((a, b) => a.id - b.id),
          }))
        }
        if (message.type === 'status') {
          onTaskUpdate(task.taskId, { status: message.status, error: message.error })
        } else if (message.type === 'done' || message.type === 'error') {
          finished = true
          onTaskUpdate(task.taskId, {
            live: false, status: message.status || 'failed',
            ...(message.type === 'error' ? { error: message.content } : {}),
          })
          socket.close()
        }
      }
      socket.onclose = () => {
        if (!cancelled && !finished) {
          onTaskUpdate(task.taskId, { connectionError: 'Connection interrupted. Reconnecting…' })
          timer = setTimeout(connect, 1000)
        }
      }
      socket.onerror = () => socket.close()
    }
    connect()
    return () => {
      cancelled = true
      clearTimeout(timer)
      socket?.close()
    }
    // A reconnect uses its durable cursor; changing events must not reopen the socket.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [task.taskId, task.live, onTaskUpdate])
}
