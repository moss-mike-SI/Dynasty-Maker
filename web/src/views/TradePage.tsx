import { useState } from 'react'
import { callTool, type PlayerRef, type TradeEval } from '../api.ts'
import { pct, signed } from '../format.ts'
import { useRosters } from '../useRosters.ts'

function PlayerPicker(props: {
  title: string
  players: PlayerRef[]
  chosen: string[]
  onToggle: (key: string) => void
}) {
  return (
    <fieldset className="picker">
      <legend>{props.title}</legend>
      {props.players.map((p) => (
        <label key={p.player_key}>
          <input
            type="checkbox"
            checked={props.chosen.includes(p.player_key)}
            onChange={() => props.onToggle(p.player_key)}
          />
          {p.name} <span className="muted small">
            {p.group} · {p.nhl_team} · {p.points_per_game.toFixed(2)} pts/game
            {p.injury ? ` · ${p.injury}` : ''}
          </span>
        </label>
      ))}
    </fieldset>
  )
}

function ResultTable({ r }: { r: TradeEval }) {
  return (
    <section>
      <h3>
        You {signed(r.a.change)} points per matchup · {r.b.team} {signed(r.b.change)} · would
        they accept: {r.accept_likelihood}
      </h3>
      {r.trading_closed && <p className="error">The trade deadline has passed.</p>}
      <table>
        <thead>
          <tr>
            <th>Team</th>
            <th>Gives</th>
            <th>Gets</th>
            <th>Pts / matchup before → after</th>
            <th>Change</th>
            <th>Playoff odds before → after</th>
          </tr>
        </thead>
        <tbody>
          {[r.a, r.b].map((s) => (
            <tr key={s.team}>
              <td>{s.team}</td>
              <td>{s.gives.join(', ')}</td>
              <td>{s.gets.join(', ')}</td>
              <td>
                {s.now_before.toFixed(1)} → {s.now_after.toFixed(1)}
              </td>
              <td className={s.change >= 0 ? 'gain' : 'loss'}>{signed(s.change)}</td>
              <td>
                {pct(s.playoff_odds_before)} → {pct(s.playoff_odds_after)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {[r.a, r.b].map(
        (s) =>
          (s.drops_required.length > 0 || s.notes.length > 0) && (
            <p key={s.team} className="muted">
              {s.team}:{' '}
              {s.drops_required.length > 0 && `must drop ${s.drops_required.join(', ')}. `}
              {s.notes.join(' ')}
            </p>
          ),
      )}
      <p className="muted small">{r.note}</p>
    </section>
  )
}

export function TradePage() {
  const rosters = useRosters()
  const [partner, setPartner] = useState<string | null>(null)
  const [give, setGive] = useState<string[]>([])
  const [get, setGet] = useState<string[]>([])
  const [result, setResult] = useState<TradeEval | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (rosters.kind === 'loading') return <p className="muted">Loading rosters…</p>
  if (rosters.kind === 'error') return <p className="error">{rosters.message}</p>
  const r = rosters.data
  const meId = r.my_team_id ?? r.teams[0].team_id
  const me = r.teams.find((t) => t.team_id === meId) ?? r.teams[0]
  const others = r.teams.filter((t) => t.team_id !== me.team_id)
  const them = others.find((t) => t.team_id === partner) ?? others[0]

  const toggle = (list: string[], set: (v: string[]) => void) => (key: string) =>
    set(list.includes(key) ? list.filter((k) => k !== key) : [...list, key])

  async function evaluate() {
    setBusy(true)
    setError(null)
    setResult(null)
    try {
      setResult(
        await callTool<TradeEval>('evaluate_trade', {
          team_a: me.team_id,
          a_gives: give,
          team_b: them.team_id,
          b_gives: get,
        }),
      )
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="controls">
        <label className="field">
          Trade with
          <select
            value={them.team_id}
            onChange={(e) => {
              setPartner(e.target.value)
              setGet([])
              setResult(null)
            }}
          >
            {others.map((t) => (
              <option key={t.team_id} value={t.team_id}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="primary"
          disabled={busy || give.length === 0 || get.length === 0}
          onClick={() => void evaluate()}
        >
          {busy ? 'Simulating…' : 'Evaluate trade'}
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {result && <ResultTable r={result} />}
      <div className="pickers">
        <PlayerPicker
          title={`You give (${me.name})`}
          players={me.players}
          chosen={give}
          onToggle={toggle(give, setGive)}
        />
        <PlayerPicker
          title={`You get (${them.name})`}
          players={them.players}
          chosen={get}
          onToggle={toggle(get, setGet)}
        />
      </div>
    </>
  )
}
