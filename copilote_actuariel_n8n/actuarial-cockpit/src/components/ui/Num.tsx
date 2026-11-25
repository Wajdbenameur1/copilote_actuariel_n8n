interface Props { value: number | null; unit?: string; decimals?: number; colored?: boolean; sign?: boolean; className?: string }

export function Num({ value, unit = '', decimals = 1, colored, sign, className }: Props) {
  if (value === null || value === undefined) return <span className="text-gray-400">—</span>
  const fmt = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(value)
  const color = colored ? (value > 0 ? 'text-risk-500' : value < 0 ? 'text-valid-500' : 'text-gray-500') : ''
  return (
    <span className={`font-mono tabular-nums ${color} ${className ?? ''}`}>
      {sign && value > 0 ? '+' : ''}{fmt}{unit ? <span className="text-gray-400 text-xs ml-0.5">{unit}</span> : null}
    </span>
  )
}
