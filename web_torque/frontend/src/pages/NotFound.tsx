import { Link } from 'react-router-dom'
import { Home } from 'lucide-react'
import { Button, ThemeToggle } from '@/design-system'

export default function NotFound() {
  return (
    <div className="min-h-screen bg-surface-page flex flex-col items-center justify-center px-4">
      <div className="absolute top-4 right-4">
        <ThemeToggle />
      </div>
      <div className="text-center">
        <h1 className="text-6xl font-bold text-brand mb-4">404</h1>
        <h2 className="text-2xl font-semibold text-content-heading mb-2">
          Page Not Found
        </h2>
        <p className="text-content-secondary mb-8 max-w-prose">
          The page you're looking for doesn't exist or has been moved.
        </p>
        <Link to="/">
          <Button>
            <Home className="h-4 w-4" />
            Go Home
          </Button>
        </Link>
      </div>
    </div>
  )
}
