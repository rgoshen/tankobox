import '@fontsource-variable/bricolage-grotesque'
import './theme.css'
import './styles.css'

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { createApp } from './app'

createRoot(document.getElementById('root')!).render(<StrictMode>{createApp().element}</StrictMode>)
