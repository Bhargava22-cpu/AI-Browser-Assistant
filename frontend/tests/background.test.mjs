import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const source = readFileSync(new URL('../public/background.js', import.meta.url), 'utf8')
function worker() {
  const order = []
  const state = { selectedTab: { id: 7, url: 'https://example.com/form' } }
  let click, receive
  const chrome = {
    action: { onClicked: { addListener(fn) { click = fn } } },
    runtime: { id: 'example-id', getURL: path => `chrome-extension://example-id/${path}`,
      onMessage: { addListener(fn) { receive = fn } } },
    sidePanel: { open: async () => { order.push('open') } },
    storage: { session: { get: async () => state, set: async patch => { order.push('save'); Object.assign(state, patch) } } },
    tabs: { get: async () => ({ url: 'https://example.com/form', status: 'complete' }), update: async () => { order.push('navigate') } },
    scripting: { executeScript: async request => {
      order.push(request.files ? 'inject-bundled-script' : 'execute-fixed-function')
      return request.files ? [] : [{ result: { url: 'https://example.com/form', text: 'Page content' } }]
    } },
  }
  vm.runInNewContext(source, { chrome, console, URL, setTimeout })
  const sender = { id: 'example-id', url: 'chrome-extension://example-id/index.html' }
  const send = message => new Promise(resolve => receive({ type: 'BROWSER_ACTION', ...message }, sender, resolve))
  return { click, receive, send, sender, order }
}

test('opens side panel before awaiting storage to preserve the toolbar user gesture', async () => {
  const { click, order } = worker()
  await click({ id: 7, url: 'https://example.com/form', title: 'Form' })
  assert.deepEqual(order, ['open', 'save'])
})

test('does not accept browser commands from content scripts or webpages', () => {
  const { receive } = worker()
  assert.equal(receive({ type: 'BROWSER_ACTION' }, { id: 'example-id', tab: { id: 7 }, url: 'https://example.com' }, () => {}), false)
  assert.equal(receive({ type: 'BROWSER_ACTION' }, { id: 'other', url: 'https://example.com' }, () => {}), false)
})

test('rejects requests targeting an unselected tab', async () => {
  const { send, order } = worker()
  const result = await send({ action: 'read_page', tabId: 8 })
  assert.equal(result.success, false)
  assert.equal(order.length, 0)
})

test('rejects cross-origin navigation without changing the tab', async () => {
  const { send, order } = worker()
  const result = await send({ action: 'navigate_page', payload: { url: 'https://other.example/form' }, tabId: 7 })
  assert.equal(result.success, false)
  assert.ok(!order.includes('navigate'))
})

test('uses packaged scripts to read the selected page', async () => {
  const { send, order } = worker()
  const result = await send({ action: 'read_page', tabId: 7 })
  assert.equal(result.success, true)
  assert.equal(result.result.text, 'Page content')
  assert.deepEqual(order, ['inject-bundled-script', 'execute-fixed-function'])
})
