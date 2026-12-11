import { useState } from 'react'
import { chat, type ChatEvent, type ChatTurn } from '../api.ts'

type Entry =
  | { kind: 'user'; text: string }
  | { kind: 'tool'; name: string; args: string }
  | { kind: 'answer'; text: string; model?: string }
  | { kind: 'error'; text: string }

const QUICK = [
  'What are my best trades right now?',
  'Who should I pick up, and who should I drop for them?',
  'Who on my roster should I drop?',
  'How strong is my roster against the rest of the league?',
  'Fix my weakest position with a trade.',
]

export function ChatPage() {
  const [entries, setEntries] = useState<Entry[]>([])
  const [history, setHistory] = useState<ChatTurn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)

  async function send(text: string) {
    if (!text.trim() || busy) return
    setBusy(true)
    setInput('')
    setEntries((e) => [...e, { kind: 'user', text }])
    let answer = ''
    try {
      await chat(text, history, (ev: ChatEvent) => {
        if (ev.type === 'tool_call') {
          setEntries((e) => [...e, { kind: 'tool', name: ev.name, args: JSON.stringify(ev.arguments) }])
        } else if (ev.type === 'answer') {
          answer = ev.text
          setEntries((e) => [...e, { kind: 'answer', text: ev.text, model: ev.model }])
        } else if (ev.type === 'error') {
          setEntries((e) => [...e, { kind: 'error', text: ev.text }])
        }
      })
      setHistory((h) => [...h, { role: 'user', content: text }, { role: 'assistant', content: answer }])
    } catch (error) {
      setEntries((e) => [...e, { kind: 'error', text: (error as Error).message }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="chat">
      <div className="quick">
        {QUICK.map((q) => (
          <button key={q} type="button" disabled={busy} onClick={() => void send(q)}>
            {q}
          </button>
        ))}
      </div>
      <div className="log">
        {entries.map((e, i) => {
          if (e.kind === 'user') return <p key={i} className="msg user">{e.text}</p>
          if (e.kind === 'tool')
            return (
              <p key={i} className="msg tool">
                called <code>{e.name}</code> <span className="muted">{e.args}</span>
              </p>
            )
          if (e.kind === 'error') return <p key={i} className="msg error">{e.text}</p>
          return (
            <div key={i} className="msg answer">
              {e.text.split('\n').map((line, j) => (
                <p key={j}>{line}</p>
              ))}
              {e.model && <p className="muted small">{e.model}</p>}
            </div>
          )
        })}
        {busy && <p className="muted">Thinking…</p>}
      </div>
      <form
        onSubmit={(ev) => {
          ev.preventDefault()
          void send(input)
        }}
      >
        <input
          value={input}
          onChange={(ev) => setInput(ev.target.value)}
          placeholder="Ask your GM…"
          aria-label="Question"
        />
        <button type="submit" disabled={busy}>
          Send
        </button>
      </form>
    </div>
  )
}
