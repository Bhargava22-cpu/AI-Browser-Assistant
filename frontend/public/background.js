// The service worker handles short browser actions; the panel owns the API connection.
chrome.action.onClicked.addListener(async tab => {
  try {
    if (!tab.id || !/^https?:/.test(tab.url || '')) return
    const opening = chrome.sidePanel.open({ tabId: tab.id })
    await chrome.storage.session.set({ selectedTab: { id: tab.id, url: tab.url, title: tab.title || '' } })
    await opening
  } catch (error) { console.warn('Could not open assistant:', error.message) }
})

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  // No page/content script may invoke this command dispatcher.
  if (sender.id !== chrome.runtime.id || sender.tab || !sender.url?.startsWith(chrome.runtime.getURL('index.html'))) return false
  if (message?.type !== 'BROWSER_ACTION') return false
  execute(message).then(result => sendResponse({ success: true, result }))
    .catch(error => sendResponse({ success: false, result: {}, error: error.message }))
  return true
})

async function execute({ action, payload = {}, tabId }) {
  const { selectedTab } = await chrome.storage.session.get('selectedTab')
  if (!selectedTab || selectedTab.id !== tabId) throw new Error('Select your target tab with the extension toolbar icon')
  const tab = await chrome.tabs.get(tabId)
  const current = new URL(tab.url)
  if (!['https:', 'http:'].includes(current.protocol)) throw new Error('This page cannot be accessed by the extension')
  if (action === 'navigate_page') {
    const target = new URL(payload.url)
    if (!['http:', 'https:'].includes(target.protocol) || target.origin !== current.origin) {
      throw new Error('Open the other website yourself, then click the extension icon on that tab and start a new command')
    }
    if (target.href !== current.href) {
      await chrome.tabs.update(tabId, { url: target.href })
      const deadline = Date.now() + 20000
      while ((await chrome.tabs.get(tabId)).status !== 'complete') {
        if (Date.now() > deadline) throw new Error('Page navigation timed out')
        await new Promise(resolve => setTimeout(resolve, 100))
      }
    }
    return { url: target.href }
  }
  if (!['read_page', 'inspect_form', 'fill_fields'].includes(action)) throw new Error('Unsupported browser action')
  try {
    await chrome.scripting.executeScript({ target: { tabId }, files: ['page-tools.js'] })
    const results = await chrome.scripting.executeScript({
      target: { tabId }, func: (name, data) => globalThis.__browserAssistant.execute(name, data), args: [action, payload],
    })
    const result = results[0]?.result
    if (!result) throw new Error('No response from selected page')
    if (result.error) throw new Error(result.error)
    return result
  } catch (error) {
    throw new Error(`${error.message}. Click the extension toolbar icon on the target page to grant access again.`)
  }
}
