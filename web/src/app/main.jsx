// React app entry (US-77). VITE_API_MODE=mock answers every API call in the browser (src/app/api/mock.js).
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'
import { App } from './App.jsx'
import { createApi, fetchTransport } from './api/client.js'
import { registerServiceWorker } from './pwa.js'

async function boot() {
  let transport = fetchTransport()
  let devMail = null
  if (import.meta.env.VITE_API_MODE === 'mock') {
    const { createMockServer, mockTransport } = await import('./api/mock.js')
    const { seedDemo } = await import('./api/seed.js')
    const server = createMockServer({ persist: true, latency: 250, autoFinish: true })
    seedDemo(server)
    window.__clipcademyMock = server
    transport = mockTransport(server)
    const { DevMail } = await import('./components/DevMail.jsx')
    devMail = <DevMail server={server} />
  }
  createRoot(document.getElementById('root')).render(
    <StrictMode>
      <App api={createApi(transport)} />
      {devMail}
    </StrictMode>,
  )
}

boot()
registerServiceWorker()
