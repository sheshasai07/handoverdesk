import type { Department, Incident } from '../api/client'

export function BrandMark({ large = false }: { large?: boolean }) {
  return (
    <span className={`brand-mark ${large ? 'brand-mark-large' : ''}`} aria-hidden="true">
      <span className="brand-cube">
        <span className="cube-face cube-front" />
        <span className="cube-face cube-back" />
        <span className="cube-face cube-right" />
        <span className="cube-face cube-left" />
        <span className="cube-face cube-top" />
        <span className="cube-face cube-bottom" />
      </span>
    </span>
  )
}

export function StatusBadge({ status }: { status: Incident['status'] }) {
  const label = { open: 'Open', assigned: 'Assigned', pending: 'Pending', completed: 'Completed' }[status]
  return <span className={`status status-${status}`}><span className="status-dot" />{label}</span>
}

export function DepartmentPicker({
  departments,
  selected,
  onChange,
}: {
  departments: Department[]
  selected: string[]
  onChange: (codes: string[]) => void
}) {
  return (
    <div className="chip-picker" aria-label="Departments">
      {departments.map((department) => (
        <label key={department.code} className={`chip-check ${selected.includes(department.code) ? 'is-selected' : ''}`}>
          <input
            type="checkbox"
            checked={selected.includes(department.code)}
            onChange={() => onChange(selected.includes(department.code)
              ? selected.filter((code) => code !== department.code)
              : [...selected, department.code])}
          />
          {department.name}
        </label>
      ))}
    </div>
  )
}

export function Notice({ message, kind = 'error' }: { message: string; kind?: 'error' | 'success' | 'info' }) {
  return <div className={`notice notice-${kind}`} role={kind === 'error' ? 'alert' : 'status'}>{message}</div>
}

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-state"><span className="empty-glyph" aria-hidden="true">◇</span><strong>{title}</strong><p>{detail}</p></div>
}

export function formatDate(value: string | null | undefined) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

export function initials(name: string) {
  return name.split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() ?? '').join('') || 'HD'
}
