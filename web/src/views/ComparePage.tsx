import { useState } from 'react'
import type { Compare, Rosters } from '../api.ts'
import { pct } from '../format.ts'
import { useRosters } from '../useRosters.ts'
import { useTool } from '../useTool.ts'

function TeamSelect(props: {
  label: string
  rosters: Rosters
  value: string
  onChange: (id: string) => void
}) {
  return (
    <label className="field">
      {props.label}
      <select value={props.value} onChange={(e) => props.onChange(e.target.value)}>
        {props.rosters.teams.map((t) => (
          <option key={t.team_id} value={t.team_id}>
            {t.name}
            {t.team_id === props.rosters.my_team_id ? ' (me)' : ''}
          </option>
        ))}
      </select>
    </label>
  )
}

function Result({ a, b }: { a: string; b: string }) {
  const state = useTool<Compare>('compare_teams', { team_a: a, team_b: b })
  if (state.kind === 'loading') return <p className="muted">Comparing…</p>
  if (state.kind === 'error') return <p className="error">{state.message}</p>
  const { a: ra, b: rb, a_win_probability } = state.data
  const groups = ra.groups.map((g) => g.group)
  return (
    <section>
      <h3>
        {ra.name} vs {rb.name}: {ra.name} wins a head-to-head week {pct(a_win_probability)} of the
        time
      </h3>
      <table>
        <thead>
          <tr>
            <th></th>
            <th>{ra.name}</th>
            <th>{rb.name}</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Record</td>
            <td>{ra.record}</td>
            <td>{rb.record}</td>
          </tr>
          <tr>
            <td>Pts / matchup (rank)</td>
            <td>
              {ra.now_score.toFixed(1)} ({ra.now_rank})
            </td>
            <td>
              {rb.now_score.toFixed(1)} ({rb.now_rank})
            </td>
          </tr>
          {groups.map((g) => {
            const ga = ra.groups.find((x) => x.group === g)
            const gb = rb.groups.find((x) => x.group === g)
            return (
              <tr key={g}>
                <td>{g} pts (league rank)</td>
                <td className={ga && gb && ga.points_per_matchup > gb.points_per_matchup ? 'better' : ''}>
                  {ga?.points_per_matchup.toFixed(1)} ({ga?.league_rank})
                </td>
                <td className={ga && gb && gb.points_per_matchup > ga.points_per_matchup ? 'better' : ''}>
                  {gb?.points_per_matchup.toFixed(1)} ({gb?.league_rank})
                </td>
              </tr>
            )
          })}
          <tr>
            <td>Depth (rank)</td>
            <td>
              {ra.depth_score.toFixed(1)} ({ra.depth_rank})
            </td>
            <td>
              {rb.depth_score.toFixed(1)} ({rb.depth_rank})
            </td>
          </tr>
          <tr>
            <td>Playoff odds</td>
            <td>{pct(ra.playoff_odds)}</td>
            <td>{pct(rb.playoff_odds)}</td>
          </tr>
          <tr>
            <td>Tier</td>
            <td className={`tier tier-${ra.tier}`}>{ra.tier}</td>
            <td className={`tier tier-${rb.tier}`}>{rb.tier}</td>
          </tr>
          <tr>
            <td>Top players</td>
            <td className="small">{ra.top_players.slice(0, 5).map((p) => p.name).join(', ')}</td>
            <td className="small">{rb.top_players.slice(0, 5).map((p) => p.name).join(', ')}</td>
          </tr>
        </tbody>
      </table>
    </section>
  )
}

export function ComparePage() {
  const rosters = useRosters()
  const [a, setA] = useState<string | null>(null)
  const [b, setB] = useState<string | null>(null)
  if (rosters.kind === 'loading') return <p className="muted">Loading teams…</p>
  if (rosters.kind === 'error') return <p className="error">{rosters.message}</p>
  const r = rosters.data
  const teamA = a ?? r.my_team_id ?? r.teams[0].team_id
  const teamB = b ?? r.teams.find((t) => t.team_id !== teamA)?.team_id ?? teamA
  return (
    <>
      <div className="controls">
        <TeamSelect label="Team A" rosters={r} value={teamA} onChange={setA} />
        <TeamSelect label="Team B" rosters={r} value={teamB} onChange={setB} />
      </div>
      {teamA === teamB ? (
        <p className="muted">Pick two different teams.</p>
      ) : (
        <Result a={teamA} b={teamB} />
      )}
    </>
  )
}
