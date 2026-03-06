import { type ReactNode } from 'react'
import { ArrowUp, ArrowDown, ArrowUpDown } from 'lucide-react'
import { cn } from '@/lib/utils'

export interface Column<T> {
  key: string
  header: string
  render?: (row: T, index: number) => ReactNode
  sortable?: boolean
  className?: string
}

type SortDirection = 'asc' | 'desc' | null

interface TableProps<T> {
  columns: Column<T>[]
  data: T[]
  sortKey?: string
  sortDirection?: SortDirection
  onSort?: (key: string) => void
  keyExtractor?: (row: T, index: number) => string | number
  className?: string
  emptyMessage?: string
}

export function Table<T extends Record<string, unknown>>({
  columns,
  data,
  sortKey,
  sortDirection,
  onSort,
  keyExtractor,
  className,
  emptyMessage = 'No data available',
}: TableProps<T>) {
  const getKey = (row: T, index: number) => {
    if (keyExtractor) return keyExtractor(row, index)
    if ('id' in row) return row.id as string | number
    return index
  }

  return (
    <div className={cn('overflow-x-auto', className)}>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border">
            {columns.map(col => (
              <th
                key={col.key}
                className={cn(
                  'px-4 py-3 text-left font-medium text-content-secondary',
                  col.sortable && 'cursor-pointer select-none',
                  col.className
                )}
                onClick={() => col.sortable && onSort?.(col.key)}
              >
                <span className="inline-flex items-center gap-1.5">
                  {col.header}
                  {col.sortable && (
                    <span className="text-content-muted">
                      {sortKey === col.key ? (
                        sortDirection === 'asc' ? (
                          <ArrowUp className="h-3.5 w-3.5" />
                        ) : (
                          <ArrowDown className="h-3.5 w-3.5" />
                        )
                      ) : (
                        <ArrowUpDown className="h-3.5 w-3.5" />
                      )}
                    </span>
                  )}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.length === 0 ? (
            <tr>
              <td
                colSpan={columns.length}
                className="px-4 py-8 text-center text-content-muted"
              >
                {emptyMessage}
              </td>
            </tr>
          ) : (
            data.map((row, index) => (
              <tr
                key={getKey(row, index)}
                className="border-b border-border hover:bg-surface-subtle transition-colors duration-150"
              >
                {columns.map(col => (
                  <td key={col.key} className={cn('px-4 py-3 text-content-body', col.className)}>
                    {col.render
                      ? col.render(row, index)
                      : (row[col.key] as ReactNode) ?? '-'}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  )
}
