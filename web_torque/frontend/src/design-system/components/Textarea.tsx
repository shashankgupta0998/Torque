import { forwardRef, type TextareaHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string
  error?: string
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ label, error, className, id, required, ...props }, ref) => {
    const textareaId = id || label?.toLowerCase().replace(/\s+/g, '-')

    return (
      <div className="w-full">
        {label && (
          <label
            htmlFor={textareaId}
            className="block text-sm font-medium text-content-body mb-1.5"
          >
            {label}
            {required && (
              <span className="text-error ml-0.5" aria-hidden="true">*</span>
            )}
          </label>
        )}
        <textarea
          ref={ref}
          id={textareaId}
          required={required}
          className={cn(
            'block w-full rounded-md px-3 py-2 text-sm',
            'bg-surface-input text-content-body',
            'border border-border',
            'placeholder:text-content-muted',
            'transition-colors duration-150',
            'focus:outline-none focus:ring-2 focus:ring-brand focus:border-brand',
            'disabled:opacity-50 disabled:cursor-not-allowed',
            'min-h-[80px] resize-y',
            error && 'border-error focus:ring-error focus:border-error',
            className,
          )}
          aria-invalid={error ? 'true' : undefined}
          {...props}
        />
        {error && (
          <p className="mt-1.5 text-sm text-error" role="alert">{error}</p>
        )}
      </div>
    )
  },
)

Textarea.displayName = 'Textarea'
