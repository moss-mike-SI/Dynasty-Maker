import type { LeagueTable } from '../api.ts'
import { pct } from '../format.ts'
import { useTool } from '../useTool.ts'

export function LeaguePage() {
  const state = useTool<LeagueTable>('league_table')
  if (state.kind === 'loading') return <p className="muted">Loading…</p>
  if (state.kind === 'error') return <p className="error">{state.message}</p>
  const { data } = state
  return (
    <>
      <p className="muted">
        Data as of {data.as_of ?? 'unknown'} · weights {data.weights_version}
      </p>
      <table>
        <thead>
          <tr>
            <th>Rank</th>
            <th>Team</th>
            <th>Record</th>
            <th title="Expected fantasy points per matchup, rest of season">Pts / matchup</th>
            <th>Depth rank</th>
            <th>Playoff odds</th>
            <th>Proj. wins</th>
            <th>Tier</th>
          </tr>
        </thead>
        <tbody>
          {data.teams.map((t) => (
            <tr key={t.team_id}>
              <td>{t.now_rank}</td>
              <td>{t.name}</td>
              <td>{t.record}</td>
              <td>{t.now_score.toFixed(1)}</td>
              <td>{t.depth_rank}</td>
              <td>{pct(t.playoff_odds)}</td>
              <td>{t.projected_wins.toFixed(1)}</td>
              <td className={`tier tier-${t.tier}`}>{t.tier}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}
