import { clsx } from 'clsx'
import type { ReactNode } from 'react'

interface Props { children: ReactNode; variant?: 'engine' | 'rag' | 'llm' | 'mock' | 'warn' | 'ok' | 'err' | 'default'; className?: string; onClick?: () => void }

const STYLES = {
  engine: 'bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200',
  rag:    'bg-purple-100 text-purple-800 dark:bg-purple-900 dark:text-purple-200 cursor-pointer hover:bg-purple-200',
  llm:    'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300',
  mock:   'bg-yellow-50 text-yellow-700 border border-yellow-300 dark:bg-yellow-900/30',
  warn:   'bg-orange-100 text-orange-800 dark:bg-orange-900 dark:text-orange-200',
  ok:     'bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200',
  err:    'bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-200',
  default:'bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-200',
}

export function Badge({ children, variant = 'default', className, onClick }: Props) {
  return (
    <span onClick={onClick} className={clsx('inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium', STYLES[variant], className)}>
      {children}
    </span>
  )
}
