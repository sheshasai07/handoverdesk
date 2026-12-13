import type { ChatMessage, ChatResult } from '../../api/client'

export type Turn = ChatMessage & { id: string; result?: ChatResult; attachments?: string[]; failed?: boolean }
const key = 'handoverdesk.chat'
export function clearChatSession() { window.sessionStorage.removeItem(key) }
export function loadTurns(owner: string): Turn[] {
  try {
    const stored = JSON.parse(window.sessionStorage.getItem(key) || 'null')
    if (stored?.owner === owner && Array.isArray(stored.turns)) return stored.turns.slice(-60)
  } catch { /* A corrupt or expired session starts empty. */ }
  return []
}
export function saveTurns(owner: string, turns: Turn[]) {
  try { window.sessionStorage.setItem(key, JSON.stringify({ owner, turns: turns.slice(-60) })) } catch { /* Storage may be full or disabled. */ }
}
export function historyFor(turns: Turn[]): ChatMessage[] {
  const pairs: ChatMessage[][] = []
  for (let i = 0; i < turns.length - 1; i++) {
    const user = turns[i], assistant = turns[i + 1]
    if (user.role === 'user' && assistant.role === 'assistant' && !assistant.failed && assistant.result) {
      pairs.push([{ role: 'user', content: user.content.slice(0, 16000) }, { role: 'assistant', content: assistant.content.slice(0, 16000) }]); i++
    }
  }
  const selected = pairs.slice(-12)
  while (selected.flat().reduce((sum, item) => sum + item.content.length, 0) > 64000) selected.shift()
  return selected.flat()
}
