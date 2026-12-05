// Packaged, fixed DOM operations. Remote responses are data, never executable code.
;(() => {
  if (globalThis.__browserAssistant) return
  let revision = ''
  let registry = new Map()

  function visible(element) {
    return element.isConnected && !!(element.offsetWidth || element.offsetHeight || element.getClientRects().length)
  }

  function label(element) {
    const associated = [...(element.labels || [])].map(item => item.innerText || item.textContent).join(' ')
    return (associated || element.getAttribute('aria-label') || element.getAttribute('placeholder') || element.name || element.id || 'Unlabelled field')
      .replace(/\s+/g, ' ').trim().slice(0, 500)
  }

  function inspect() {
    revision = crypto.randomUUID()
    registry = new Map()
    const fields = []
    const warnings = []
    const documents = [document]
    for (const frame of document.querySelectorAll('iframe')) {
      try { if (frame.contentDocument) documents.push(frame.contentDocument); else warnings.push('A cross-origin frame must be filled manually.') }
      catch { warnings.push('A cross-origin frame must be filled manually.') }
    }
    for (const doc of documents) {
      const radios = new Map()
      for (const element of doc.querySelectorAll('input, textarea, select')) {
        if (!visible(element) || element.disabled || element.readOnly) continue
        const inputType = (element.type || '').toLowerCase()
        if (['hidden', 'submit', 'button', 'reset', 'image'].includes(inputType)) continue
        if (inputType === 'file') { warnings.push('Choose upload files manually in your browser.'); continue }
        const fieldLabel = label(element)
        const purpose = `${fieldLabel} ${element.closest('fieldset')?.querySelector('legend')?.textContent || ''}`
        if (inputType === 'password' || /^(cc-|one-time-code|current-password|new-password)/i.test(element.autocomplete || '') || /password|one.time|\botp\b|verification code|\bcard\b|\bcvv\b|\biban\b|\bpayment\b|expir(y|ation)|\bagree\b|\bconsent\b|accept.*terms/i.test(purpose)) {
          warnings.push('A sensitive or agreement field requires manual input.'); continue
        }
        if (inputType === 'radio' && element.name) {
          const key = element.form || doc
          const groups = radios.get(key) || new Map()
          if (!radios.has(key)) radios.set(key, groups)
          const existing = groups.get(element.name)
          if (existing) {
            existing.elements.push(element)
            existing.field.options.push(fieldLabel)
            continue
          }
          const id = crypto.randomUUID()
          const legend = element.closest('fieldset')?.querySelector('legend')?.textContent
          const field = { id, label: (legend || element.name).slice(0, 500), type: 'radio', required: element.required, options: [fieldLabel] }
          const entry = { elements: [element], field }
          registry.set(id, entry); groups.set(element.name, entry); fields.push(field)
          continue
        }
        const id = crypto.randomUUID()
        const type = element.tagName === 'SELECT' ? 'select' : element.tagName === 'TEXTAREA' ? 'textarea' : inputType === 'checkbox' ? 'checkbox' : 'text'
        const field = { id, label: fieldLabel, type, required: element.required,
          options: type === 'select' ? [...element.options].slice(0, 200).map(option => option.text) : [] }
        registry.set(id, { elements: [element], field }); fields.push(field)
        if (fields.length >= 200) break
      }
      if (fields.length >= 200) break
    }
    return { url: location.href, revision, fields, warnings: [...new Set(warnings)].slice(0, 20) }
  }

  function fill({ url, revision: expected, answers }) {
    if (url !== location.href || expected !== revision) throw new Error('The page changed after field inspection; run the command again')
    if (!Array.isArray(answers) || answers.length > 200) throw new Error('Invalid field plan')
    const fields = answers.map(({ id, value }) => {
      const entry = registry.get(id)
      if (!entry) throw new Error('Unknown field ID')
      const { field, elements } = entry
      if (elements.some(element => !visible(element) || element.disabled || element.readOnly)) throw new Error('The form changed after inspection')
      if (typeof value === 'object' && !Array.isArray(value)) throw new Error('Invalid field value')
      return { id, label: field.label, ...setValue(elements, field, value) }
    })
    return { fields, submitted: false }
  }

  function setValue(elements, field, value) {
    try {
      const element = elements[0]
      const win = element.ownerDocument.defaultView
      if (field.type === 'radio') {
        const selected = elements.find((item, index) => String(field.options[index]).toLowerCase() === String(value).toLowerCase() || item.value === String(value))
        if (!selected) throw new Error('No matching radio option')
        Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'checked').set.call(selected, true)
        selected.dispatchEvent(new win.Event('input', { bubbles: true }))
        selected.dispatchEvent(new win.Event('change', { bubbles: true }))
      } else if (field.type === 'checkbox') {
        const yes = typeof value === 'boolean' ? value : /^(true|yes|1|checked)$/i.test(String(value))
        if (typeof value !== 'boolean' && !/^(true|false|yes|no|1|0|checked|unchecked)$/i.test(String(value))) throw new Error('Checkbox answer must be yes or no')
        Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'checked').set.call(element, yes)
      } else if (field.type === 'select') {
        const values = (Array.isArray(value) ? value : [value]).map(String)
        const options = [...element.options]
        const matched = values.map(text => options.find(option => option.value === text || option.text.toLowerCase() === text.toLowerCase()))
        if (matched.some(option => !option) || (!element.multiple && matched.length !== 1)) throw new Error('No matching select option')
        for (const option of options) option.selected = matched.includes(option)
      } else {
        const prototype = field.type === 'textarea' ? win.HTMLTextAreaElement.prototype : win.HTMLInputElement.prototype
        const text = String(value).slice(0, 20000)
        Object.getOwnPropertyDescriptor(prototype, 'value').set.call(element, text)
        if (element.value !== text) throw new Error('This field rejected the supplied value')
      }
      element.dispatchEvent(new win.Event('input', { bubbles: true }))
      element.dispatchEvent(new win.Event('change', { bubbles: true }))
      if (element.validity && !element.validity.valid) throw new Error(element.validationMessage || 'Field validation failed')
      return { success: true }
    } catch (error) { return { success: false, error: error.message } }
  }

  globalThis.__browserAssistant = {
    execute(action, payload = {}) {
      try {
        if (action === 'read_page') return { url: location.href, title: document.title, text: document.body.innerText.slice(0, 16000) }
        if (action === 'inspect_form') return inspect()
        if (action === 'fill_fields') return fill(payload)
        throw new Error('Unsupported page action')
      } catch (error) { return { error: error.message } }
    },
  }
})()
