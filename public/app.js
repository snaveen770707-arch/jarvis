(() => {
  'use strict'

  const chatArea  = document.getElementById('chatArea')
  const inputForm = document.getElementById('inputForm')
  const userInput = document.getElementById('userInput')
  const sendBtn   = document.getElementById('sendBtn')
  const clearBtn  = document.getElementById('clearBtn')

  // Conversation history sent to the function for multi-turn context
  let history = []

  // ── Helpers ──────────────────────────────────────────────────────────────

  function removeWelcome() {
    const w = chatArea.querySelector('.welcome')
    if (w) w.remove()
  }

  function scrollToBottom() {
    chatArea.scrollTop = chatArea.scrollHeight
  }

  function setLoading(on) {
    sendBtn.disabled = on
    userInput.readOnly = on
  }

  // Minimal markdown: **bold**, `code`, ```block```, newlines → <br>
  function renderMarkdown(text) {
    // Escape HTML first
    const escaped = text
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')

    // Fenced code blocks
    const codeBlocked = escaped.replace(/```[\s\S]*?```/g, (match) => {
      const inner = match.slice(3, -3).replace(/^\w+\n/, '') // strip lang hint
      return `<pre><code>${inner.trim()}</code></pre>`
    })

    // Inline formatting
    return codeBlocked
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.+?)\*/g, '<em>$1</em>')
      .replace(/\n/g, '<br>')
  }

  // ── Append a message row ──────────────────────────────────────────────────

  function appendMessage(role, content, isError = false) {
    const row = document.createElement('div')
    row.className = `message-row ${role}`

    const label = document.createElement('div')
    label.className = 'bubble-label'
    label.textContent = role === 'user' ? 'YOU' : 'JARVIS'

    const bubble = document.createElement('div')
    bubble.className = 'bubble' + (isError ? ' error' : '')

    if (role === 'assistant' && !isError) {
      bubble.innerHTML = renderMarkdown(content)
    } else {
      bubble.textContent = content
    }

    const wrapper = document.createElement('div')
    wrapper.style.maxWidth = '72%'
    wrapper.appendChild(label)
    wrapper.appendChild(bubble)

    row.appendChild(wrapper)
    chatArea.appendChild(row)
    scrollToBottom()
    return row
  }

  // ── Thinking indicator ────────────────────────────────────────────────────

  function showThinking() {
    const row = document.createElement('div')
    row.className = 'message-row assistant thinking'

    const label = document.createElement('div')
    label.className = 'bubble-label'
    label.textContent = 'JARVIS'

    const bubble = document.createElement('div')
    bubble.className = 'bubble'
    bubble.innerHTML = '<div class="dots"><span></span><span></span><span></span></div>'

    const wrapper = document.createElement('div')
    wrapper.appendChild(label)
    wrapper.appendChild(bubble)
    row.appendChild(wrapper)
    chatArea.appendChild(row)
    scrollToBottom()
    return row
  }

  // ── Send a message ────────────────────────────────────────────────────────

  async function sendMessage(text) {
    removeWelcome()
    appendMessage('user', text)
    history.push({ role: 'user', content: text })

    setLoading(true)
    const thinkingRow = showThinking()

    try {
      const res = await fetch('/.netlify/functions/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, history: history.slice(0, -1) }),
      })

      const data = await res.json()
      thinkingRow.remove()

      if (!res.ok || data.error) {
        appendMessage('assistant', data.error || 'Something went wrong. Please try again.', true)
        // Remove the user message from history on error
        history.pop()
      } else {
        appendMessage('assistant', data.reply)
        history.push({ role: 'assistant', content: data.reply })
      }
    } catch {
      thinkingRow.remove()
      appendMessage('assistant', 'Network error — please check your connection and try again.', true)
      history.pop()
    } finally {
      setLoading(false)
      userInput.focus()
    }
  }

  // ── Auto-resize textarea ──────────────────────────────────────────────────

  function resizeTextarea() {
    userInput.style.height = 'auto'
    userInput.style.height = Math.min(userInput.scrollHeight, 140) + 'px'
  }

  userInput.addEventListener('input', resizeTextarea)

  // ── Submit on Enter (Shift+Enter = newline) ───────────────────────────────

  userInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      inputForm.requestSubmit()
    }
  })

  // ── Form submit ───────────────────────────────────────────────────────────

  inputForm.addEventListener('submit', (e) => {
    e.preventDefault()
    const text = userInput.value.trim()
    if (!text) return
    userInput.value = ''
    resizeTextarea()
    sendMessage(text)
  })

  // ── Clear conversation ────────────────────────────────────────────────────

  clearBtn.addEventListener('click', () => {
    chatArea.innerHTML = ''
    history = []

    const welcome = document.createElement('div')
    welcome.className = 'welcome'
    welcome.innerHTML = `
      <div class="welcome-icon" aria-hidden="true">◈</div>
      <p class="welcome-title">How can I help you today?</p>
      <p class="welcome-hint">Ask me anything — I'm here to assist.</p>
    `
    chatArea.appendChild(welcome)
    userInput.focus()
  })

  // Auto-focus on load
  userInput.focus()
})()
