import { useRef, useEffect, useState, KeyboardEvent } from 'react'
import { Send, Paperclip, Loader2, X } from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import { useStore } from '../../store'
import { MessageBubble } from './MessageBubble'
import { QualityDialog } from './QualityDialog'

const SUGGESTIONS = [
  'marge de risque et SCR',
  'faire un provisionnement GRCODE 353',
  'inflation de 3 % à 5 %',
  'facteurs de développement +10 % ?',
  'best estimate Solvabilité II',
  'taux −100 pb impact fonds propres',
]

export function ChatPanel() {
  const { messages, loading, sendMsg, setFile, setGrcode, currentFile } = useStore()
  const [input, setInput] = useState('')
  const [dragging, setDragging] = useState(false)
  const [pendingFile, setPendingFile] = useState<File | null>(null)
  const [showQuality, setShowQuality] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const textRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading, showQuality])

  const handleSend = async () => {
    const q = input.trim()
    if (!q || loading) return
    setInput('')
    await sendMsg(q)
  }

  const handleKey = (e: KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend() }
  }

  const handleFile = (files: FileList | null) => {
    if (!files) return
    const f = files[0]
    if (!f) return
    const ext = f.name.split('.').pop()?.toLowerCase()
    // CSV / XLSX / PDF → ouvrir dialogue Qualité interactif
    if (ext === 'csv' || ext === 'xlsx' || ext === 'xls' || ext === 'pdf') {
      setPendingFile(f)
      setShowQuality(true)
    } else {
      // Format non pris en charge par l'agent Qualité → attacher directement
      setFile(f)
      addSystemMsg(`📎 Fichier joint : ${f.name} (${(f.size / 1024).toFixed(1)} Ko) — posez une question pour lancer l'analyse.`)
    }
  }

  const addSystemMsg = (content: string) => {
    useStore.setState(s => ({
      messages: [...s.messages, {
        id: crypto.randomUUID(), role: 'system' as const,
        content, timestamp: new Date()
      }]
    }))
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault(); setDragging(false)
    handleFile(e.dataTransfer.files)
  }

  // Appelé quand le dialogue Qualité se termine (toutes décisions prises)
  const handleQualityComplete = (qualiteResult: Record<string, unknown>, grcode: number | null) => {
    setShowQuality(false)
    setPendingFile(null)
    if (pendingFile) setFile(pendingFile)
    if (grcode) setGrcode(grcode)
    // Construire un message résumé de la qualité
    const nbCorr = (qualiteResult as Record<string,unknown>)?.nb_corrections ?? 0
    const statut = (qualiteResult as Record<string,unknown>)?.statut ?? 'OK'
    addSystemMsg(`✅ Qualité terminée — statut ${statut}, ${nbCorr} correction(s). Vous pouvez maintenant demander le provisionnement.`)
    // Stocker le résultat qualité pour l'utiliser dans l'orchestrateur
    useStore.setState({ lastResponse: { ...(useStore.getState().lastResponse as Record<string,unknown> ?? {}), qualite: qualiteResult } as Record<string,unknown> })
  }

  return (
    <div className="flex flex-col h-full"
      onDragOver={e => { e.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4 scrollbar-thin">
        {messages.length === 0 && !showQuality && (
          <div className="text-center mt-10 space-y-4">
            <div className="text-4xl">🎯</div>
            <h2 className="text-lg font-bold text-gray-700 dark:text-gray-200">Actuarial Cockpit</h2>
            <p className="text-gray-500 text-xs max-w-xs mx-auto">
              Connecté à <span className="font-mono text-accent-600">localhost:8000</span> ·
              Provisionnement · Stress · Deep Learning · RAG Solvabilité II
            </p>
            <div className="flex flex-wrap gap-2 justify-center max-w-sm mx-auto pt-2">
              {SUGGESTIONS.map(s => (
                <button key={s} onClick={() => { setInput(s); textRef.current?.focus() }}
                  className="px-3 py-1.5 text-xs rounded-full bg-white dark:bg-gray-800 border hover:border-accent-400 hover:text-accent-600 dark:hover:text-accent-400 transition-colors">
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map(m => <MessageBubble key={m.id} msg={m} />)}

        {/* Dialogue Qualité interactif */}
        <AnimatePresence>
          {showQuality && pendingFile && (
            <QualityDialog
              file={pendingFile}
              onComplete={handleQualityComplete}
              onCancel={() => { setShowQuality(false); setPendingFile(null) }}
            />
          )}
        </AnimatePresence>

        {loading && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex gap-3 items-start">
            <div className="w-8 h-8 rounded-full bg-navy-500 text-white flex items-center justify-center text-sm flex-shrink-0">🎯</div>
            <div className="bg-white dark:bg-gray-800 rounded-2xl rounded-tl-sm border px-4 py-3 flex items-center gap-2 text-sm text-gray-400">
              <Loader2 size={14} className="animate-spin text-accent-500" />
              Agents en cours d'exécution…
            </div>
          </motion.div>
        )}

        {dragging && (
          <div className="fixed inset-0 bg-accent-500/20 border-4 border-dashed border-accent-500 z-50 flex items-center justify-center text-accent-700 font-semibold text-lg pointer-events-none rounded-2xl">
            📂 Déposez votre fichier ici
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Fichier courant */}
      {currentFile && (
        <div className="px-3 pb-1 flex items-center gap-1">
          <span className="text-xs bg-blue-50 dark:bg-blue-900/30 border border-blue-200 dark:border-blue-700 text-blue-700 dark:text-blue-300 px-2 py-0.5 rounded-full flex items-center gap-1">
            📎 {currentFile.name}
            <button onClick={() => setFile(null)} className="hover:text-red-500 ml-0.5">
              <X size={10} />
            </button>
          </span>
        </div>
      )}

      {/* Zone de saisie */}
      <div className="border-t bg-white dark:bg-gray-900 px-3 py-3">
        <div className="flex items-end gap-2">
          <input type="file" ref={fileRef} className="hidden" accept=".csv,.xlsx,.xls,.pdf"
            onChange={e => handleFile(e.target.files)} />
          <button onClick={() => fileRef.current?.click()}
            className="flex-shrink-0 p-2 rounded-xl hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-400 hover:text-accent-500 transition-colors"
            title="Importer CSV / XLSX / PDF">
            <Paperclip size={18} />
          </button>
          <textarea
            ref={textRef}
            value={input}
            onChange={e => { setInput(e.target.value); e.target.style.height = 'auto'; e.target.style.height = Math.min(e.target.scrollHeight, 120) + 'px' }}
            onKeyDown={handleKey}
            rows={1}
            placeholder="Posez une question… ex. 'marge de risque et SCR', 'inflation de 3% à 5%', 'IBNR GRCODE 353'"
            className="flex-1 resize-none border rounded-xl px-3 py-2.5 text-sm bg-gray-50 dark:bg-gray-800 focus:outline-none focus:ring-2 focus:ring-accent-500 focus:border-transparent min-h-[42px] max-h-[120px]"
          />
          <button onClick={handleSend} disabled={!input.trim() || loading}
            className="flex-shrink-0 w-10 h-10 rounded-xl bg-accent-500 hover:bg-accent-600 disabled:bg-gray-200 dark:disabled:bg-gray-700 text-white flex items-center justify-center transition-colors">
            {loading ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}
          </button>
        </div>
      </div>
    </div>
  )
}
