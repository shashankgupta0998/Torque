import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useNavigate, Link } from 'react-router-dom'
import { UserPlus } from 'lucide-react'
import { Button, Input, Card, ThemeToggle } from '@/design-system'
import { register as registerApi } from '@/services/auth'
import { useAuthStore } from '@/stores/authStore'

const registerSchema = z
  .object({
    name: z.string().min(2, 'Name must be at least 2 characters'),
    phone: z.string().min(10, 'Enter a valid 10-digit phone number').max(10),
    email: z.string().email('Enter a valid email'),
    password: z.string().min(8, 'Password must be at least 8 characters'),
    confirm_password: z.string(),
  })
  .refine((d) => d.password === d.confirm_password, {
    message: 'Passwords do not match',
    path: ['confirm_password'],
  })

type RegisterForm = z.infer<typeof registerSchema>

export default function Register() {
  const navigate = useNavigate()
  const setAuth = useAuthStore((s) => s.setAuth)
  const [error, setError] = useState('')

  const {
    register: reg,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterForm>({
    resolver: zodResolver(registerSchema) as any,
  })

  async function onSubmit(data: RegisterForm) {
    setError('')
    try {
      const res = await registerApi({
        name: data.name,
        phone: data.phone,
        email: data.email,
        password: data.password,
      })
      setAuth(res.user, {
        access_token: res.access_token,
        refresh_token: res.refresh_token,
      })
      navigate('/customer')
    } catch (err: unknown) {
      const msg =
        err && typeof err === 'object' && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response
              ?.data?.detail
          : undefined
      setError(msg || 'Registration failed. Please try again.')
    }
  }

  return (
    <div className="min-h-screen bg-surface-page flex flex-col items-center justify-center px-4 py-8">
      <div className="absolute top-4 right-4">
        <ThemeToggle />
      </div>

      <div className="w-full max-w-sm">
        <div className="text-center mb-8">
          <h1 className="text-3xl font-bold text-brand">Torqe</h1>
          <p className="text-content-secondary mt-2 text-sm">
            Create your account
          </p>
        </div>

        <Card className="p-6">
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <div className="flex items-center gap-2 mb-2">
              <UserPlus className="h-5 w-5 text-brand" />
              <h2 className="text-xl font-semibold text-content-heading">
                Register
              </h2>
            </div>

            {error && (
              <div className="bg-error-bg text-error text-sm px-3 py-2 rounded-md">
                {error}
              </div>
            )}

            <Input
              label="Full Name"
              placeholder="Enter your name"
              required
              error={errors.name?.message}
              {...reg('name')}
            />

            <Input
              label="Email"
              placeholder="Enter your email"
              type="email"
              required
              error={errors.email?.message}
              {...reg('email')}
            />

            <Input
              label="Phone Number"
              placeholder="10-digit number"
              type="tel"
              maxLength={10}
              required
              error={errors.phone?.message}
              {...reg('phone')}
            />

            <Input
              label="Password"
              placeholder="Min 8 characters"
              type="password"
              required
              error={errors.password?.message}
              {...reg('password')}
            />

            <Input
              label="Confirm Password"
              placeholder="Re-enter password"
              type="password"
              required
              error={errors.confirm_password?.message}
              {...reg('confirm_password')}
            />

            <Button
              type="submit"
              className="w-full"
              loading={isSubmitting}
            >
              Create Account
            </Button>

            <p className="text-center text-sm text-content-secondary">
              Already have an account?{' '}
              <Link
                to="/login"
                className="text-brand hover:text-brand-hover font-medium transition-colors duration-150"
              >
                Sign In
              </Link>
            </p>
          </form>
        </Card>
      </div>
    </div>
  )
}
