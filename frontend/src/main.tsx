import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import '@fontsource-variable/inter-tight'
import { App } from './app/App'
import { SmoothNavigation } from './app/SmoothNavigation'
import { SessionProvider } from './features/accounts/Session'
import './styles/index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <SmoothNavigation><App /></SmoothNavigation>
      </SessionProvider>
    </BrowserRouter>
  </StrictMode>,
)
