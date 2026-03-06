import { useCallback, useRef, useState } from 'react'
import { Upload, X } from 'lucide-react'
import { cn } from '@/lib/utils'

interface FileUploadProps {
  label?: string
  accept?: string
  maxFiles?: number
  maxSizeMB?: number
  onChange: (files: File[]) => void
  error?: string
  className?: string
}

export function FileUpload({
  label,
  accept = 'image/*',
  maxFiles = 5,
  maxSizeMB = 5,
  onChange,
  error,
  className,
}: FileUploadProps) {
  const [files, setFiles] = useState<File[]>([])
  const inputRef = useRef<HTMLInputElement>(null)

  const handleFiles = useCallback(
    (incoming: FileList | null) => {
      if (!incoming) return
      const arr = Array.from(incoming)
      const valid = arr.filter((f) => f.size <= maxSizeMB * 1024 * 1024)
      const next = [...files, ...valid].slice(0, maxFiles)
      setFiles(next)
      onChange(next)
    },
    [files, maxFiles, maxSizeMB, onChange],
  )

  const remove = (idx: number) => {
    const next = files.filter((_, i) => i !== idx)
    setFiles(next)
    onChange(next)
  }

  return (
    <div className={cn('w-full', className)}>
      {label && (
        <p className="block text-sm font-medium text-content-body mb-1.5">{label}</p>
      )}
      <div
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          handleFiles(e.dataTransfer.files)
        }}
        className={cn(
          'border-2 border-dashed border-border rounded-lg p-6',
          'flex flex-col items-center justify-center gap-2 cursor-pointer',
          'hover:border-brand-muted hover:bg-surface-subtle transition-colors duration-150',
          error && 'border-error',
        )}
      >
        <Upload className="h-6 w-6 text-content-muted" />
        <p className="text-sm text-content-secondary">
          Click or drag files here
        </p>
        <p className="text-xs text-content-muted">
          Max {maxFiles} files, {maxSizeMB}MB each
        </p>
        <input
          ref={inputRef}
          type="file"
          accept={accept}
          multiple={maxFiles > 1}
          onChange={(e) => handleFiles(e.target.files)}
          className="hidden"
        />
      </div>

      {files.length > 0 && (
        <ul className="mt-2 space-y-1">
          {files.map((f, i) => (
            <li key={i} className="flex items-center justify-between text-sm text-content-body bg-surface-subtle rounded-md px-3 py-1.5">
              <span className="truncate">{f.name}</span>
              <button
                type="button"
                onClick={() => remove(i)}
                className="ml-2 text-content-muted hover:text-error transition-colors duration-150"
                aria-label={`Remove ${f.name}`}
              >
                <X className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {error && (
        <p className="mt-1.5 text-sm text-error" role="alert">{error}</p>
      )}
    </div>
  )
}
