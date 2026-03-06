import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useNavigate, Link } from 'react-router-dom'
import { LogIn } from 'lucide-react'
import { Button, Input, Card, ThemeToggle } from '@/design-system'
import { login } from '@/services/auth'
import { useAuthStore } from '@/stores/authStore'

const loginSchema = z.object({
  email: z.string().email('Enter a valid email address'),
  password: z.string().min(1, 'Password is required'),
})

type LoginForm = z.infer<typeof loginSchema>

export default function Login() {
  const navigate = useNavigate()
  const setAuth = useAuthStore((s) => s.setAuth)
  const [error, setError] = useState('')

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
  })

  async function onSubmit(data: LoginForm) {
    setError('')
    try {
      const res = await login(data.email, data.password)
      setAuth(res.user, {
        access_token: res.access_token,
        refresh_token: res.refresh_token,
      })
      // Route based on role
      const role = res.user.role
      if (role === 'admin') navigate('/admin')
      else if (role === 'driver') navigate('/driver')
      else if (
        role === 'provider_owner' ||
        role === 'provider_pricing_manager' ||
        role === 'provider_operations_manager'
      )
        navigate('/provider')
      else navigate('/customer')
    } catch (err: unknown) {
      const msg =
        err && typeof err === 'object' && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response
              ?.data?.detail
          : undefined
      setError(msg || 'Login failed. Please check your credentials.')
    }
  }

  return (
    <div className="min-h-screen bg-surface-page flex flex-col items-center justify-center px-4">
      <div className="absolute top-4 right-4">
        <ThemeToggle />
      </div>

      <div className="w-full max-w-sm">
        <div className="text-center mb-8">
          <h1 className="text-3xl font-bold text-brand">Torqe</h1>
          <p className="text-content-secondary mt-2 text-sm">
            Vehicle service booking platform
          </p>
        </div>

        <Card className="p-6">
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <div className="flex items-center gap-2 mb-2">
              <LogIn className="h-5 w-5 text-brand" />
              <h2 className="text-xl font-semibold text-content-heading">
                Sign In
              </h2>
            </div>

            {error && (
              <div className="bg-error-bg text-error text-sm px-3 py-2 rounded-md">
                {error}
              </div>
            )}

            <Input
              label="Email"
              placeholder="Enter your email"
              type="email"
              required
              error={errors.email?.message}
              {...register('email')}
            />

            <Input
              label="Password"
              placeholder="Enter password"
              type="password"
              required
              error={errors.password?.message}
              {...register('password')}
            />

            <Button
              type="submit"
              className="w-full"
              loading={isSubmitting}
            >
              Sign In
            </Button>

            <p className="text-center text-sm text-content-secondary">
              Don't have an account?{' '}
              <Link
                to="/register"
                className="text-brand hover:text-brand-hover font-medium transition-colors duration-150"
              >
                Register
              </Link>
            </p>
          </form>
        </Card>
      </div>
    </div>
  )
}
