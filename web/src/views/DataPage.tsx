import { useState } from 'react'
import { refreshInjuries, uploadFile, type DataStatus, type LoadResult } from '../api.ts'
import { useTool } from '../useTool.ts'

function Status({ version }: { version: number }) {
  const state = useTool<DataStatus>('data_status', { _v: version })
  if (state.kind === 'loading') return <p className="muted">Loading…</p>
  if (state.kind === 'error') return <p className="error">{state.message}</p>
  const d = state.data
  return (
    <section>
      <h3>How current is the data?</h3>
      <table>
        <tbody>
          <tr>
            <td>League rosters (ESPN)</td>
            <td>{d.league_snapshot ?? 'not loaded'}</td>
          </tr>
          <tr>
            <td>Projections</td>
            <td>
              {d.projections_source} · file date {d.projections_file_date ?? 'unknown'}
            </td>
          </tr>
          <tr>
            <td>Injury report</td>
            <td>{d.injury_report_date ?? 'not loaded'}</td>
          </tr>
          <tr>
            <td>Days to trade deadline</td>
            <td>{d.days_to_trade_deadline}</td>
          </tr>
          <tr>
            <td>Model weights</td>
            <td>{d.weights_version}</td>
          </tr>
        </tbody>
      </table>
      {d.warnings.length > 0 && (
        <ul className="warnings">
          {d.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
      <h3>Recent loads</h3>
      <ul className="moves small">
        {d.last_ingests.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
    </section>
  )
}

function describe(r: LoadResult): string {
  return `Loaded ${r.rows} rows from ${r.source}.`
}

export function DataPage() {
  const [version, setVersion] = useState(0)
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  async function run(action: () => Promise<LoadResult>) {
    setBusy(true)
    setMessage(null)
    try {
      setMessage({ ok: true, text: describe(await action()) })
      setVersion((v) => v + 1)
    } catch (e) {
      setMessage({ ok: false, text: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }

  function onFile(kind: 'projections' | 'injuries') {
    return (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0]
      e.target.value = ''
      if (file) void run(() => uploadFile(kind, file))
    }
  }

  return (
    <>
      <section>
        <h3>Update data</h3>
        <div className="controls">
          <button type="button" className="primary" disabled={busy} onClick={() => void run(refreshInjuries)}>
            Refresh injuries from ESPN
          </button>
          <label className="file">
            Upload projections (CSG CSV export)
            <input type="file" accept=".csv" disabled={busy} onChange={onFile('projections')} />
          </label>
          <label className="file">
            Upload injury report (CSV)
            <input type="file" accept=".csv" disabled={busy} onChange={onFile('injuries')} />
          </label>
        </div>
        {busy && <p className="muted">Loading…</p>}
        {message && <p className={message.ok ? 'gain' : 'error'}>{message.text}</p>}
        <p className="muted small">
          Uploads are all-or-nothing: if any row is wrong, nothing changes. League rosters reload each
          time you start the app with start-gm.bat.
        </p>
      </section>
      <Status version={version} />
    </>
  )
}
