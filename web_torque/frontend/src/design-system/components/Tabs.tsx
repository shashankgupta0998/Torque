import { useState, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface Tab {
  key: string
  label: string
  content: ReactNode
}

interface TabsProps {
  tabs: Tab[]
  defaultTab?: string
  className?: string
  onChange?: (key: string) => void
}

export function Tabs({ tabs, defaultTab, className, onChange }: TabsProps) {
  const [active, setActive] = useState(defaultTab || tabs[0]?.key || '')

  const handleChange = (key: string) => {
    setActive(key)
    onChange?.(key)
  }

  const activeTab = tabs.find((t) => t.key === active)

  return (
    <div className={className}>
      <div className="flex border-b border-border" role="tablist">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={tab.key === active}
            onClick={() => handleChange(tab.key)}
            className={cn(
              'px-4 py-2.5 text-sm font-medium transition-colors duration-150',
              'border-b-2 -mb-px',
              'focus:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-inset',
              tab.key === active
                ? 'border-brand text-brand'
                : 'border-transparent text-content-secondary hover:text-content-body hover:border-border-strong',
            )}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" className="pt-4">
        {activeTab?.content}
      </div>
    </div>
  )
}
