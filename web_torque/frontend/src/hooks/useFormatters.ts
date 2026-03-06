/**
 * Formatting utilities for Indian locale -- rupee and date formatting.
 */

/**
 * Format a number or numeric string as Indian Rupees.
 * Uses the Indian grouping system: last 3 digits, then groups of 2.
 */
export function formatINR(value: number | string | undefined | null): string {
  if (value === undefined || value === null) return '\u20B90'
  const num = typeof value === 'string' ? parseFloat(value) : value
  if (isNaN(num)) return '\u20B90'

  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(num)
}

/**
 * Format an ISO date string to Indian format: "04 Mar 2026"
 */
export function formatDate(dateStr: string | undefined | null): string {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  if (isNaN(d.getTime())) return '-'
  return d.toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

/**
 * Format an ISO date string to date + time: "04 Mar 2026, 10:30 AM"
 */
export function formatDateTime(dateStr: string | undefined | null): string {
  if (!dateStr) return '-'
  const d = new Date(dateStr)
  if (isNaN(d.getTime())) return '-'
  return d.toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  })
}
