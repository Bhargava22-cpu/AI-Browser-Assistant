import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

const source = readFileSync(fileURLToPath(new URL('../public/page-tools.js', import.meta.url)), 'utf8')
function page(html) {
  const dom = new JSDOM(html, { url: 'https://example.com/form', runScripts: 'outside-only' })
  Object.defineProperty(dom.window.HTMLElement.prototype, 'innerText', { get() { return this.textContent } })
  dom.window.HTMLElement.prototype.getClientRects = () => [{ width: 100, height: 20 }]
  dom.window.eval(source)
  return { window: dom.window, document: dom.window.document, api: dom.window.__browserAssistant }
}

// eval here loads the locally bundled script in an isolated test DOM; production never evaluates remote code.
test('detects labels and fills controls without submitting the form', () => {
  const { document, api } = page(`<form><label for="name">Full name</label><input id="name">
    <label for="role">Role</label><select id="role"><option value="ml">Machine learning</option></select>
    <label for="bio">About you</label><textarea id="bio"></textarea>
    <label for="news">Newsletter</label><input id="news" type="checkbox"><button type="submit">Submit</button></form>`)
  let submitted = false
  document.querySelector('form').addEventListener('submit', () => { submitted = true })
  const snapshot = api.execute('inspect_form')
  assert.equal(snapshot.fields.length, 4)
  const values = ['Test User', 'Machine learning', 'I study aerospace.', 'yes']
  const result = api.execute('fill_fields', { url: snapshot.url, revision: snapshot.revision,
    answers: snapshot.fields.map((field, index) => ({ id: field.id, value: values[index] })) })
  assert.ok(result.fields.every(field => field.success))
  assert.equal(document.querySelector('#name').value, 'Test User')
  assert.equal(document.querySelector('#role').value, 'ml')
  assert.equal(document.querySelector('#bio').value, 'I study aerospace.')
  assert.equal(document.querySelector('#news').checked, true)
  assert.equal(submitted, false)
})

test('does not expose passwords or file uploads as editable remote fields', () => {
  const { api } = page('<input type="password" aria-label="Password"><input type="file"><input aria-label="Full name">')
  const snapshot = api.execute('inspect_form')
  assert.deepEqual([...snapshot.fields].map(field => field.label), ['Full name'])
  assert.equal(snapshot.warnings.length, 2)
})

test('rejects stale form plans and arbitrary actions', () => {
  const { api } = page('<input aria-label="Full name">')
  const snapshot = api.execute('inspect_form')
  api.execute('inspect_form')
  assert.match(api.execute('fill_fields', { url: snapshot.url, revision: snapshot.revision, answers: [] }).error, /page changed/)
  assert.match(api.execute('execute_javascript', { code: 'alert(1)' }).error, /Unsupported/)
})

test('radio groups are filled from their option labels', () => {
  const { api, document } = page('<fieldset><legend>Team</legend><label><input type="radio" name="team" value="a">Alpha</label><label><input type="radio" name="team" value="b">Beta</label></fieldset>')
  const snapshot = api.execute('inspect_form')
  assert.equal(snapshot.fields.length, 1)
  const result = api.execute('fill_fields', { url: snapshot.url, revision: snapshot.revision,
    answers: [{ id: snapshot.fields[0].id, value: 'Beta' }] })
  assert.equal(result.fields[0].success, true)
  assert.equal(document.querySelector('[value="b"]').checked, true)
})

test('page text is returned as data and clipped to the configured limit', () => {
  const { api } = page(`<p>${'x'.repeat(20000)}</p>`)
  const result = api.execute('read_page')
  assert.equal(result.url, 'https://example.com/form')
  assert.equal(result.text.length, 16000)
})
