export type Health = { status: string; version: string }

export async function getHealth(): Promise<Health> {
  const response = await fetch('/api/health')
  if (!response.ok) {
    throw new Error(`API returned ${response.status}`)
  }
  return (await response.json()) as Health
}

/** Call one GM tool. Every number on screen comes from these results. */
export async function callTool<T>(name: string, args: Record<string, unknown> = {}): Promise<T> {
  const response = await fetch(`/api/tools/${name}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(args),
  })
  const body = (await response.json().catch(() => ({}))) as { detail?: unknown }
  if (!response.ok) {
    const detail = typeof body.detail === 'string' ? body.detail : `API returned ${response.status}`
    throw new Error(detail)
  }
  return body as T
}

export type ChatEvent =
  | { type: 'tool_call'; name: string; arguments: Record<string, unknown> }
  | { type: 'tool_result'; name: string; content: string }
  | { type: 'answer'; text: string; model?: string }
  | { type: 'error'; text: string }
  | { type: 'done' }

export type ChatTurn = { role: 'user' | 'assistant'; content: string }

/** Stream the agent's events (server-sent events over a POST). */
export async function chat(
  message: string,
  history: ChatTurn[],
  onEvent: (event: ChatEvent) => void,
): Promise<void> {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, history }),
  })
  if (!response.ok || !response.body) {
    throw new Error(`API returned ${response.status}`)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() ?? ''
    for (const part of parts) {
      const line = part.trim()
      if (line.startsWith('data:')) {
        onEvent(JSON.parse(line.slice(5)) as ChatEvent)
      }
    }
  }
}

// Shapes of the tool results the pages use (a subset of the pydantic models in dynasty/tools.py).

export type PlayerRef = {
  player_key: string
  name: string
  group: string
  nhl_team: string
  points_per_game: number
  injury: string | null
}

export type LeagueTable = {
  as_of: string | null
  weights_version: string
  teams: {
    team_id: string
    name: string
    record: string
    now_score: number
    now_rank: number
    depth_rank: number
    playoff_odds: number
    projected_wins: number
    tier: string
  }[]
}

export type TeamReport = {
  as_of: string | null
  name: string
  record: string
  now_score: number
  now_rank: number
  depth_score: number
  depth_rank: number
  playoff_odds: number
  tier: string
  groups: { group: string; points_per_matchup: number; league_rank: number }[]
  strengths: string[]
  weaknesses: string[]
  injured: PlayerRef[]
  top_players: PlayerRef[]
}

export type TradeTargets = {
  proposals: {
    partner: string
    you_give: string[]
    you_get: string[]
    your_change: number
    their_change: number
    accept_likelihood: string
    your_playoff_odds_before: number | null
    your_playoff_odds_after: number | null
    drops_required: string[]
  }[]
  trading_closed: boolean
  note: string
}

export type FreeAgents = {
  moves: {
    add: PlayerRef
    drop: string | null
    gain_this_matchup: number
    gain_per_matchup_rest_of_season: number
  }[]
  acquisitions_remaining: string
}

export type Drops = {
  candidates: { player: PlayerRef; loss_per_matchup: number; start_share: number }[]
}
