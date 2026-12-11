import { useEffect, useState } from 'react'
import { getHealth } from './api.ts'
import { pages, type PageId } from './pages.ts'
import { ChatPage } from './views/ChatPage.tsx'
import { ComparePage } from './views/ComparePage.tsx'
import { DataPage } from './views/DataPage.tsx'
import { LeaguePage } from './views/LeaguePage.tsx'
import { TeamPage } from './views/TeamPage.tsx'
import { TradePage } from './views/TradePage.tsx'

type ApiState = { kind: 'checking' } | { kind: 'up'; version: string } | { kind: 'down' }

function apiLabel(api: ApiState): string {
  if (api.kind === 'up') return `API connected (v${api.version})`
  if (api.kind === 'down') return 'API not running. Start it with: uv run dynasty serve'
  return 'Checking API\u2026'
}

function App() {
  const [pageId, setPageId] = useState<PageId>('league')
  const [api, setApi] = useState<ApiState>({ kind: 'checking' })

  useEffect(() => {
    let cancelled = false
    getHealth()
      .then((health) => {
        if (!cancelled) setApi({ kind: 'up', version: health.version })
      })
      .catch(() => {
        if (!cancelled) setApi({ kind: 'down' })
      })
    return () => {
      cancelled = true
    }
  }, [])

  const page = pages.find((candidate) => candidate.id === pageId) ?? pages[0]

  return (
    <>
      <header>
        <h1>Dynasty-Maker</h1>
        <p className={`api api-${api.kind}`} role="status">
          {apiLabel(api)}
        </p>
      </header>
      <nav aria-label="Pages">
        {pages.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-current={item.id === page.id ? 'page' : undefined}
            onClick={() => setPageId(item.id)}
          >
            {item.title}
          </button>
        ))}
      </nav>
      <main>
        <h2>{page.title}</h2>
        <p>{page.summary}</p>
        {page.id === 'league' && <LeaguePage />}
        {page.id === 'team' && <TeamPage />}
        {page.id === 'compare' && <ComparePage />}
        {page.id === 'trade' && <TradePage />}
        {page.id === 'chat' && <ChatPage />}
        {page.id === 'data' && <DataPage />}
      </main>
    </>
  )
}

export default App
