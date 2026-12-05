import { useEffect, useState } from 'react'
import { getConnection, isExtension, post, request } from '../api'

export default function useBrowserBridge(tasks) {
  const [error, setError] = useState(null)
  const clientId = getConnection().clientId
  const active = tasks.some(task => task.live && task.browserClientId === clientId)

  useEffect(() => {
    if (!isExtension || !active) return
    let stopped = false
    let timer
    async function poll() {
      try {
        const actions = await request(`/browser/${clientId}/requests`)
        for (const action of actions) {
          if (stopped) break
          const cacheKey = `browser-result:${action.id}`
          let result = (await chrome.storage.session.get(cacheKey))[cacheKey]
          if (!result && action.status === 'pending') {
            if (!(await post(`/browser/requests/${action.id}/claim`, { client_id: clientId })).claimed) continue
            const { taskTabs = {} } = await chrome.storage.session.get('taskTabs')
            const tabId = taskTabs[action.task_id]
            if (!Number.isInteger(tabId)) {
              result = { success: false, result: {}, error: 'No selected tab is associated with this command. Click the toolbar icon and try again.' }
            } else {
              try { result = await chrome.runtime.sendMessage({ type: 'BROWSER_ACTION', action: action.action, payload: action.payload, tabId }) }
              catch (err) { result = { success: false, result: {}, error: err.message } }
            }
            if (!result) result = { success: false, result: {}, error: 'The browser worker did not respond' }
            await chrome.storage.session.set({ [cacheKey]: result })
          }
          if (result) {
            await post(`/browser/requests/${action.id}/result`, { ...result, client_id: clientId })
            await chrome.storage.session.remove(cacheKey)
          }
        }
        if (!stopped) setError(null)
      } catch (err) { if (!stopped) setError(err.message) }
      finally { if (!stopped) timer = setTimeout(poll, 500) }
    }
    poll()
    return () => { stopped = true; clearTimeout(timer) }
  }, [active, clientId])
  return error
}
