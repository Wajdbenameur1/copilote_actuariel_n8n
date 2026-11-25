import { create } from 'zustand'
import type { OrchResponse } from '../api'
import { callOrchestrer } from '../api'

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  response?: OrchResponse
  error?: string
  timestamp: Date
}

interface AppState {
  // Theme
  dark: boolean
  toggleDark: () => void

  // Active tab in workspace
  activeTab: 'triangle' | 'results' | 'stress' | 'deepLearning' | 'rag' | 'report'
  setActiveTab: (t: AppState['activeTab']) => void

  // Messages
  messages: Message[]
  loading: boolean
  sendMsg: (text: string, file?: File, grcode?: number) => Promise<void>
  clearHistory: () => void

  // File state
  currentFile: File | null
  currentGrcode: number | null
  setFile: (f: File | null) => void
  setGrcode: (g: number | null) => void

  // Last real response (drives workspace)
  lastResponse: OrchResponse | null
}

export const useStore = create<AppState>((set, get) => ({
  dark: false,
  toggleDark: () => {
    const d = !get().dark
    set({ dark: d })
    document.documentElement.classList.toggle('dark', d)
  },

  activeTab: 'results',
  setActiveTab: t => set({ activeTab: t }),

  messages: [],
  loading: false,

  currentFile: null,
  currentGrcode: null,
  setFile: f => set({ currentFile: f }),
  setGrcode: g => set({ currentGrcode: g }),

  sendMsg: async (text, file, grcode) => {
    const id = crypto.randomUUID()
    const userMsg: Message = { id, role: 'user', content: text, timestamp: new Date() }
    set(s => ({ messages: [...s.messages, userMsg], loading: true }))

    const f = file ?? get().currentFile ?? undefined
    const g = grcode ?? get().currentGrcode ?? undefined

    try {
      const response = await callOrchestrer(text, f, g)

      // ── Demande de clarification GRCODE ──────────────────────────────────
      if ((response as Record<string, unknown>).statut === 'CLARIFICATION') {
        const clarif = (response as Record<string, unknown>).needs_clarification as Record<string, unknown>
        const codes = (response as Record<string, unknown>).grcode_disponibles as number[]
        set(s => ({
          messages: [...s.messages, {
            id: crypto.randomUUID(),
            role: 'system' as const,
            content: `__GRCODE_SELECT__::${JSON.stringify(codes)}::${text}`,
            timestamp: new Date(),
          }],
          loading: false,
        }))
        return
      }

      const a = response.agents_actives ?? {}
      let tab: AppState['activeTab'] = 'results'
      if (a.deep_learning) tab = 'deepLearning'
      else if (a.stress) tab = 'stress'
      else if (a.rag && !a.provisionnement) tab = 'rag'
      else if (a.qualite || a.provisionnement) tab = 'results'

      set(s => ({
        messages: [...s.messages, {
          id: crypto.randomUUID(), role: 'assistant',
          content: response.rapport ?? '',
          response, timestamp: new Date(),
        }],
        loading: false,
        lastResponse: response,
        activeTab: tab,
      }))
    } catch (e) {
      set(s => ({
        messages: [...s.messages, {
          id: crypto.randomUUID(), role: 'assistant',
          content: '', error: (e as Error).message, timestamp: new Date(),
        }],
        loading: false,
      }))
    }
  },

  clearHistory: () => set({ messages: [], lastResponse: null }),

  lastResponse: null,
}))
