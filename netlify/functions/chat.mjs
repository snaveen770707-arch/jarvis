import OpenAI from 'openai'

const openai = new OpenAI()

const SYSTEM_PROMPT = `You are Jarvis, an advanced AI assistant. You are knowledgeable, precise, and helpful.
Respond concisely and clearly. You can assist with questions, analysis, coding, writing, and general tasks.
If you do not know something, say so honestly rather than guessing.`

export default async (req) => {
  if (req.method !== 'POST') {
    return new Response('Method Not Allowed', { status: 405 })
  }

  let body
  try {
    body = await req.json()
  } catch {
    return Response.json({ error: 'Invalid JSON body' }, { status: 400 })
  }

  const { message, history = [] } = body

  if (!message || typeof message !== 'string' || message.trim() === '') {
    return Response.json({ error: 'message is required' }, { status: 400 })
  }

  const safeHistory = Array.isArray(history)
    ? history.slice(-20).filter(
        (m) =>
          m &&
          typeof m === 'object' &&
          (m.role === 'user' || m.role === 'assistant') &&
          typeof m.content === 'string',
      )
    : []

  const messages = [
    { role: 'system', content: SYSTEM_PROMPT },
    ...safeHistory,
    { role: 'user', content: message.trim() },
  ]

  try {
    const completion = await openai.chat.completions.create({
      model: process.env.OPENAI_MODEL || 'gpt-4o',
      messages,
      max_tokens: 1024,
    })

    const reply = completion.choices[0]?.message?.content ?? ''
    return Response.json({ reply })
  } catch (err) {
    console.error('OpenAI error:', err?.message ?? err)
    const status = err?.status ?? 500
    return Response.json({ error: 'Failed to get a response from the AI.' }, { status })
  }
}
