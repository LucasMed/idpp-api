import { humanize } from '../utils'

export default function StatusBadge({ status }: { status: string }) {
  return <span className={`status-badge status-${status}`}>{humanize(status)}</span>
}
