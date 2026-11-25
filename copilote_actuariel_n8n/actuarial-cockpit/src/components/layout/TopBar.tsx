import { Sun, Moon, PanelLeft, PanelLeftClose, Wifi, WifiOff } from 'lucide-react'
import { useState, useEffect } from 'react'
import { useStore } from '../../store'

export function TopBar() {
  const { dark, toggleDark, sidebarOpen, toggleSidebar } = useStore()
  const [apiOk, setApiOk] = useState<boolean | null>(null)
  const API = (import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000'

  useEffect(() => {
    fetch(`${API}/sante`)
      .then(r => r.ok ? r.json() : Promise.reject())
      .then(() => setApiOk(true))
      .catch(() => setApiOk(false))
  }, [])

  return (
    <header className="h-13 bg-[#0B1F3A] text-white flex items-center px-4 gap-3 flex-shrink-0 shadow-lg z-10" style={{ height: '52px' }}>
      <button onClick={toggleSidebar} className="hover:bg-white/10 p-1.5 rounded-lg transition-colors">
        {sidebarOpen ? <PanelLeftClose size={17} /> : <PanelLeft size={17} />}
      </button>

      <div className="flex items-center gap-2">
        <span className="text-base">🎯</span>
        <div>
          <div className="font-bold text-sm leading-none">Actuarial Cockpit</div>
          <div className="text-[10px] text-blue-200 leading-none">Copilote Actuariel · ESPRIT</div>
        </div>
      </div>

      <div className="hidden sm:flex items-center gap-1 text-[10px] bg-white/10 px-2 py-1 rounded-full text-blue-100">
        Qualité · Provisionnement · Stress · Deep Learning · RAG
      </div>

      <div className="flex-1" />

      {/* Statut API */}
      <div className={`flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full ${apiOk === true ? 'bg-green-500/20 text-green-300' : apiOk === false ? 'bg-red-500/20 text-red-300' : 'bg-gray-500/20 text-gray-300'}`}>
        {apiOk === true ? <><Wifi size={11} /> localhost:8000</> :
         apiOk === false ? <><WifiOff size={11} /> API hors ligne</> :
         <><span className="animate-pulse">●</span> Connexion…</>}
      </div>

      {/* Dark mode */}
      <button onClick={toggleDark} className="hover:bg-white/10 p-1.5 rounded-lg transition-colors">
        {dark ? <Sun size={16} /> : <Moon size={16} />}
      </button>
    </header>
  )
}
