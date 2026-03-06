import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { User, Mail, Phone, Shield, LogOut } from 'lucide-react'
import {
  Button,
  Card,
  Input,
  Badge,
  Skeleton,
  ConfirmModal,
} from '@/design-system'
import { useAuthStore } from '@/stores/authStore'
import { getProfile, updateProfile, type UpdateProfileDTO } from '@/services/customers'
import { useState } from 'react'

export default function Profile() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { user, clearAuth, setUser } = useAuthStore()
  const [showLogout, setShowLogout] = useState(false)
  const [isEditing, setIsEditing] = useState(false)

  const { data: profile, isLoading } = useQuery({
    queryKey: ['profile'],
    queryFn: getProfile,
  })

  const form = useForm<UpdateProfileDTO>({
    values: {
      full_name: profile?.full_name ?? '',
      email: profile?.email ?? '',
    },
  })

  const updateMutation = useMutation({
    mutationFn: (data: UpdateProfileDTO) => updateProfile(data),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['profile'] })
      if (user) {
        setUser({
          ...user,
          full_name: updated.full_name,
          email: updated.email,
        })
      }
      setIsEditing(false)
    },
  })

  const handleLogout = () => {
    clearAuth()
    navigate('/login', { replace: true })
  }

  const kycBadgeVariant =
    profile?.kyc_status === 'verified'
      ? 'success'
      : profile?.kyc_status === 'rejected'
        ? 'error'
        : 'warning'

  if (isLoading) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold text-content-heading">Profile</h1>
        <div className="bg-surface border border-border rounded-lg p-6">
          <Skeleton variant="text" lines={5} />
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-content-heading">Profile</h1>

      {/* User Info */}
      <Card className="p-4 md:p-6 space-y-4">
        <div className="flex items-center gap-4">
          <div className="flex items-center justify-center h-14 w-14 rounded-full bg-brand-light text-brand font-bold text-xl">
            {profile?.full_name
              ?.split(' ')
              .slice(0, 2)
              .map((n) => n[0])
              .join('')
              .toUpperCase() || 'U'}
          </div>
          <div>
            <h2 className="text-lg font-semibold text-content-heading">
              {profile?.full_name}
            </h2>
            <Badge variant={kycBadgeVariant}>
              <Shield className="h-3 w-3 mr-1" />
              KYC {profile?.kyc_status?.charAt(0).toUpperCase()}{profile?.kyc_status?.slice(1)}
            </Badge>
          </div>
        </div>

        {!isEditing ? (
          <div className="space-y-3 pt-2">
            <div className="flex items-center gap-3">
              <User className="h-4 w-4 text-content-muted shrink-0" />
              <div>
                <p className="text-xs text-content-muted">Name</p>
                <p className="text-sm text-content-body">{profile?.full_name}</p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <Mail className="h-4 w-4 text-content-muted shrink-0" />
              <div>
                <p className="text-xs text-content-muted">Email</p>
                <p className="text-sm text-content-body">{profile?.email || 'Not set'}</p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <Phone className="h-4 w-4 text-content-muted shrink-0" />
              <div>
                <p className="text-xs text-content-muted">Phone</p>
                <p className="text-sm text-content-body">{profile?.phone}</p>
              </div>
            </div>

            <Button
              variant="secondary"
              size="sm"
              onClick={() => setIsEditing(true)}
              className="mt-2"
            >
              Edit Profile
            </Button>
          </div>
        ) : (
          <form
            onSubmit={form.handleSubmit((data) => updateMutation.mutate(data))}
            className="space-y-4 pt-2"
          >
            <Input
              label="Full Name"
              error={form.formState.errors.full_name?.message}
              {...form.register('full_name', {
                required: 'Name is required',
                minLength: { value: 2, message: 'Name is too short' },
              })}
            />
            <Input
              label="Email"
              type="email"
              error={form.formState.errors.email?.message}
              {...form.register('email', {
                pattern: {
                  value: /^[^\s@]+@[^\s@]+\.[^\s@]+$/,
                  message: 'Enter a valid email',
                },
              })}
            />

            {updateMutation.error && (
              <p className="text-sm text-error">
                {(updateMutation.error as { message?: string }).message || 'Failed to update profile'}
              </p>
            )}

            <div className="flex gap-3">
              <Button type="submit" loading={updateMutation.isPending}>
                Save
              </Button>
              <Button variant="ghost" onClick={() => setIsEditing(false)}>
                Cancel
              </Button>
            </div>
          </form>
        )}
      </Card>

      {/* Notification Preferences */}
      <Card className="p-4 md:p-6 space-y-3">
        <h2 className="text-lg font-semibold text-content-heading">
          Notification Preferences
        </h2>
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-medium text-content-body">Email Notifications</p>
            <p className="text-xs text-content-muted">Receive booking updates via email</p>
          </div>
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              type="checkbox"
              defaultChecked
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-surface-subtle peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-brand rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-surface after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-brand border border-border" />
          </label>
        </div>
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-medium text-content-body">SMS Notifications</p>
            <p className="text-xs text-content-muted">Receive booking updates via SMS</p>
          </div>
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              type="checkbox"
              defaultChecked
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-surface-subtle peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-brand rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-surface after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-brand border border-border" />
          </label>
        </div>
      </Card>

      {/* Logout */}
      <Button
        variant="danger"
        onClick={() => setShowLogout(true)}
        className="w-full"
      >
        <LogOut className="h-4 w-4 mr-2" />
        Logout
      </Button>

      <ConfirmModal
        open={showLogout}
        onClose={() => setShowLogout(false)}
        onConfirm={handleLogout}
        title="Logout"
        description="Are you sure you want to logout?"
        confirmLabel="Logout"
        confirmVariant="danger"
      />
    </div>
  )
}
