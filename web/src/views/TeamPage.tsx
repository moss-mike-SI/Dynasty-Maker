import type { Drops, FreeAgents, TeamReport, TradeTargets } from '../api.ts'
import { pct, signed } from '../format.ts'
import { useTool } from '../useTool.ts'

function Report() {
  const state = useTool<TeamReport>('team_report')
  if (state.kind === 'loading') return <p className="muted">Loading team…</p>
  if (state.kind === 'error') return <p className="error">{state.message}</p>
  const r = state.data
  return (
    <section>
      <h3>
        {r.name} · {r.record} · rank {r.now_rank} · playoff odds {pct(r.playoff_odds)} ({r.tier})
      </h3>
      <p>
        {r.now_score.toFixed(1)} expected points per matchup (depth {r.depth_score.toFixed(1)}).
        Strong: {r.strengths.join(', ')}. Weak: {r.weaknesses.join(', ')}.
      </p>
      <table>
        <thead>
          <tr>
            <th>Group</th>
            <th>Pts / matchup</th>
            <th>League rank</th>
          </tr>
        </thead>
        <tbody>
          {r.groups.map((g) => (
            <tr key={g.group}>
              <td>{g.group}</td>
              <td>{g.points_per_matchup.toFixed(1)}</td>
              <td>{g.league_rank}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {r.injured.length > 0 && (
        <p className="muted">
          Injured: {r.injured.map((p) => `${p.name} (${p.injury})`).join('; ')}
        </p>
      )}
    </section>
  )
}

function Trades() {
  const state = useTool<TradeTargets>('trade_targets')
  if (state.kind === 'loading') return <p className="muted">Searching trades… (a few seconds)</p>
  if (state.kind === 'error') return <p className="error">{state.message}</p>
  const t = state.data
  return (
    <section>
      <h3>Best trades</h3>
      {t.trading_closed && <p className="error">The trade deadline has passed.</p>}
      {t.proposals.length === 0 && <p className="muted">No trade found that helps you.</p>}
      <ul className="moves">
        {t.proposals.map((p, i) => (
          <li key={i}>
            <b>{p.partner}</b>: give {p.you_give.join(' + ')}, get {p.you_get.join(' + ')}
            <span className="gain">{signed(p.your_change)}</span>
            <span className="muted">
              {' '}
              them {signed(p.their_change)} · accept: {p.accept_likelihood}
              {p.your_playoff_odds_after !== null &&
                ` · your playoff odds ${pct(p.your_playoff_odds_before)} → ${pct(p.your_playoff_odds_after)}`}
              {p.drops_required.length > 0 && ` · you must drop ${p.drops_required.join(', ')}`}
            </span>
          </li>
        ))}
      </ul>
      <p className="muted small">{t.note}</p>
    </section>
  )
}

function Pickups() {
  const state = useTool<FreeAgents>('free_agents')
  if (state.kind === 'loading') return <p className="muted">Checking free agents…</p>
  if (state.kind === 'error') return <p className="error">{state.message}</p>
  const f = state.data
  return (
    <section>
      <h3>Free-agent pickups</h3>
      <p className="muted small">Acquisitions left this matchup: {f.acquisitions_remaining}</p>
      <ul className="moves">
        {f.moves.map((m) => (
          <li key={m.add.player_key}>
            Add <b>{m.add.name}</b> ({m.add.group}, {m.add.nhl_team})
            {m.drop ? `, drop ${m.drop}` : ''}
            <span className="gain">{signed(m.gain_per_matchup_rest_of_season)}</span>
            <span className="muted"> per matchup · this week {signed(m.gain_this_matchup)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function DropList() {
  const state = useTool<Drops>('drop_candidates')
  if (state.kind === 'loading') return <p className="muted">Loading…</p>
  if (state.kind === 'error') return <p className="error">{state.message}</p>
  return (
    <section>
      <h3>Drop candidates</h3>
      <ul className="moves">
        {state.data.candidates.map((d) => (
          <li key={d.player.player_key}>
            <b>{d.player.name}</b> ({d.player.group}) costs {d.loss_per_matchup.toFixed(1)} points per
            matchup if dropped
            {d.player.injury && <span className="muted"> · {d.player.injury}</span>}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function TeamPage() {
  return (
    <>
      <Report />
      <Trades />
      <Pickups />
      <DropList />
    </>
  )
}
