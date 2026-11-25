import { clsx } from 'clsx'
import type { ReactNode } from 'react'

interface Tab { id: string; label: string; icon?: ReactNode }
interface Props { tabs: Tab[]; active: string; onChange: (id: string) => void }

export function Tabs({ tabs, active, onChange }: Props) {
  return (
    <div className="flex gap-1 border-b border-gray-200 dark:border-gray-700 px-3 pt-2">
      {tabs.map(t => (
        <button key={t.id} onClick={() => onChange(t.id)}
          className={clsx(
            'flex items-center gap-1.5 px-3 py-2 text-sm font-medium rounded-t-lg border-b-2 transition-colors',
            t.id === active
              ? 'border-accent-500 text-accent-600 dark:text-accent-400 bg-accent-50 dark:bg-accent-900/20'
              : 'border-transparent text-gray-500 hover:text-gray-700 dark:hover:text-gray-300 hover:border-gray-300'
          )}>
          {t.icon}
          <span>{t.label}</span>
        </button>
      ))}
    </div>
  )
}
