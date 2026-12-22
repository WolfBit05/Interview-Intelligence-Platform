import { useEffect, useState } from 'react'
import './styles/app.css'
import Home from './pages/Home'

function App() {
  const [theme, setTheme] = useState(() => {
    const savedTheme = localStorage.getItem('iip-theme')

    return savedTheme ||
      (window.matchMedia('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light')
  })

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('iip-theme', theme)
  }, [theme])

  const toggleTheme = () => {
    setTheme(current => current === 'light' ? 'dark' : 'light')
  }

  return (
    <Home
      theme={theme}
      onToggleTheme={toggleTheme}
    />
  )
}

export default App