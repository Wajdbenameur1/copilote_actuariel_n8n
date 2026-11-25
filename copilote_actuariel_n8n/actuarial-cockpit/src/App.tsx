import { useStore } from './store'
import { TopBar } from './components/layout/TopBar'
import { ChatPanel } from './components/chat/ChatPanel'
import { Tabs } from './components/ui/Tabs'
import { TriangleTab } from './components/workspace/TriangleTab'
import { ResultsTab } from './components/workspace/ResultsTab'
import { StressTab } from './components/workspace/StressTab'
import { DeepLearningTab } from './components/workspace/DeepLearningTab'
import { RAGTab } from './components/workspace/RAGTab'
import { ReportTab } from './components/workspace/ReportTab'
import { History, Plus, Trash2, FileText } from 'lucide-react'
import { clsx } from 'clsx'

const TABS = [
  { id: 'results',  label: 'Résultats',      icon: '📊' },
  { id: 'triangle', label: 'Triangle',       icon: '🔢' },
  { id: 'stress',   label: 'Stress',         icon: '⚡' },
  { id: 'deepLearning', label: 'Deep Learning', icon: '🧠' },
  { id: 'rag',      label: 'Sources RAG',    icon: '📚' },
  { id: 'report',   label: 'Rapport',        icon: '📋' },
]

export default function App() {
  const { activeTab, setActiveTab, sidebarOpen, messages, clearHistory, currentFile } = useStore()

  return (
    <div className="flex flex-col h-screen overflow-hidden bg-gray-50 dark:bg-gray-950">
      <TopBar />

      <div className="flex flex-1 overflow-hidden">
        {/* ── Sidebar ── */}
        <aside className={clsx(
          'flex-shrink-0 bg-white dark:bg-gray-900 border-r flex flex-col transition-all duration-200 overflow-hidden',
          sidebarOpen ? 'w-48' : 'w-0'
        )}>
          <div className="p-2.5 border-b flex items-center justify-between">
            <span className="text-xs font-semibold text-gray-500 uppercase tracking-wide">Historique</span>
            <div className="flex gap-0.5">
              <button onClick={clearHistory} title="Effacer tout"
                className="p-1 hover:bg-red-50 dark:hover:bg-red-900/20 text-gray-300 hover:text-red-500 rounded transition-colors">
                <Trash2 size={11} />
              </button>
              <button title="Nouvelle conversation"
                className="p-1 hover:bg-accent-50 dark:hover:bg-accent-900/20 text-gray-300 hover:text-accent-500 rounded transition-colors">
                <Plus size={11} />
              </button>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-2 space-y-0.5">
            {messages.length === 0 ? (
              <div className="text-center mt-6 px-3 space-y-1">
                <History size={18} className="mx-auto text-gray-200" />
                <p className="text-xs text-gray-300">Aucune conversation</p>
              </div>
            ) : (
              messages.filter(m => m.role === 'user').slice(-10).map(m => (
                <div key={m.id} className="px-2 py-1.5 rounded-lg text-xs text-gray-500 dark:text-gray-400 hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer truncate" title={m.content}>
                  {m.content.substring(0, 35)}{m.content.length > 35 ? '…' : ''}
                </div>
              ))
            )}
          </div>

          {currentFile && (
            <div className="border-t p-2">
              <div className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1 px-1">Fichier actif</div>
              <div className="flex items-center gap-1.5 px-2 py-1 text-xs text-blue-600 dark:text-blue-400">
                <FileText size={11} className="flex-shrink-0" />
                <span className="truncate">{currentFile.name}</span>
              </div>
            </div>
          )}
        </aside>

        {/* ── Zone principale split-screen ── */}
        <div className="flex flex-1 overflow-hidden min-w-0">

          {/* Chat (40%) */}
          <div className="w-2/5 min-w-[320px] border-r flex flex-col bg-white dark:bg-gray-900 overflow-hidden">
            <div className="h-9 flex items-center px-4 border-b bg-gray-50 dark:bg-gray-800 flex-shrink-0">
              <span className="text-xs font-semibold text-gray-500 uppercase tracking-wide">💬 Chat Actuariel</span>
            </div>
            <ChatPanel />
          </div>

          {/* Workspace (60%) */}
          <div className="flex-1 min-w-0 flex flex-col bg-gray-50 dark:bg-gray-950 overflow-hidden">
            <Tabs
              tabs={TABS.map(t => ({ id: t.id, label: t.label, icon: <span>{t.icon}</span> }))}
              active={activeTab}
              onChange={id => setActiveTab(id as typeof activeTab)}
            />
            <div className="flex-1 overflow-hidden">
              {activeTab === 'triangle' && <TriangleTab />}
              {activeTab === 'results'  && <ResultsTab />}
              {activeTab === 'stress'   && <StressTab />}
              {activeTab === 'deepLearning' && <DeepLearningTab />}
              {activeTab === 'rag'      && <RAGTab />}
              {activeTab === 'report'   && <ReportTab />}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
