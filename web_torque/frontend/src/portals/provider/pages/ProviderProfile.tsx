import { useState, useCallback } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import {
  Building2,
  MapPin,
  Phone,
  Mail,
  Star,
  ShieldCheck,
  ShieldAlert,
  Clock,
  Save,
  Pencil,
  X,
  Plus,
} from 'lucide-react'
import {
  Card,
  Button,
  Input,
  Textarea,
  Badge,
  Skeleton,
  FileUpload,
} from '@/design-system'
import { cn } from '@/lib/utils'
import {
  getMyProfile,
  updateMyProfile,
  uploadProfilePhoto,
} from '@/services/provider-portal'
import type {
  ProviderProfile as ProviderProfileType,
  UpdateProviderProfileDTO,
} from '@/services/provider-portal'

const DAYS_OF_WEEK = [
  { key: 'mon', label: 'Monday' },
  { key: 'tue', label: 'Tuesday' },
  { key: 'wed', label: 'Wednesday' },
  { key: 'thu', label: 'Thursday' },
  { key: 'fri', label: 'Friday' },
  { key: 'sat', label: 'Saturday' },
  { key: 'sun', label: 'Sunday' },
] as const

const profileSchema = z.object({
  business_name: z.string().min(2, 'Business name must be at least 2 characters'),
  address: z.string().min(5, 'Address must be at least 5 characters'),
  city: z.string().min(2, 'City is required'),
  description: z.string().optional(),
  phone: z.string().min(10, 'Valid phone number required'),
  email: z.string().email('Valid email required').or(z.literal('')).optional(),
  bay_count: z.coerce.number().min(1, 'At least 1 bay required').max(50, 'Maximum 50 bays'),
  pickup_radius_km: z.coerce.number().min(0).max(100).optional(),
})

type ProfileForm = z.infer<typeof profileSchema>

function KycStatusDisplay({ status }: { status: string }) {
  if (status === 'verified') {
    return (
      <div className="flex items-center gap-1.5">
        <ShieldCheck className="h-4 w-4 text-success" />
        <Badge variant="success">Verified</Badge>
      </div>
    )
  }
  return (
    <div className="flex items-center gap-1.5">
      <ShieldAlert className="h-4 w-4 text-warning" />
      <Badge variant="warning">{status === 'pending' ? 'Pending' : status}</Badge>
    </div>
  )
}

export default function ProviderProfile() {
  const queryClient = useQueryClient()
  const [isEditing, setIsEditing] = useState(false)
  const [editingHours, setEditingHours] = useState(false)
  const [workingHours, setWorkingHours] = useState<
    Record<string, { open: string; close: string }>
  >({})

  const profileQuery = useQuery<ProviderProfileType>({
    queryKey: ['provider', 'profile'],
    queryFn: getMyProfile,
  })

  const updateMutation = useMutation({
    mutationFn: (payload: UpdateProviderProfileDTO) => updateMyProfile(payload),
    onSuccess: () => {
      setIsEditing(false)
      queryClient.invalidateQueries({ queryKey: ['provider', 'profile'] })
    },
  })

  const hoursMutation = useMutation({
    mutationFn: (hours: Record<string, { open: string; close: string }>) =>
      updateMyProfile({ working_hours: hours }),
    onSuccess: () => {
      setEditingHours(false)
      queryClient.invalidateQueries({ queryKey: ['provider', 'profile'] })
    },
  })

  const photoMutation = useMutation({
    mutationFn: (file: File) => uploadProfilePhoto(file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['provider', 'profile'] })
    },
  })

  const form = useForm<ProfileForm>({
    resolver: zodResolver(profileSchema) as any,
  })

  const startEditing = useCallback(() => {
    const profile = profileQuery.data
    if (!profile) return
    form.reset({
      business_name: profile.business_name,
      address: profile.address,
      city: profile.city,
      description: profile.description ?? '',
      phone: profile.phone,
      email: profile.email ?? '',
      bay_count: profile.bay_count,
      pickup_radius_km: profile.pickup_radius_km ?? 0,
    })
    setIsEditing(true)
  }, [profileQuery.data, form])

  const startEditingHours = useCallback(() => {
    const profile = profileQuery.data
    if (!profile) return
    setWorkingHours(profile.working_hours ?? {})
    setEditingHours(true)
  }, [profileQuery.data])

  const handleSave = useCallback(
    (values: ProfileForm) => {
      updateMutation.mutate({
        business_name: values.business_name,
        address: values.address,
        city: values.city,
        description: values.description,
        phone: values.phone,
        email: values.email || undefined,
        bay_count: values.bay_count,
        pickup_radius_km: values.pickup_radius_km,
      })
    },
    [updateMutation],
  )

  const handleHourChange = useCallback(
    (day: string, field: 'open' | 'close', value: string) => {
      setWorkingHours((prev) => ({
        ...prev,
        [day]: { ...prev[day], [field]: value },
      }))
    },
    [],
  )

  const toggleDay = useCallback(
    (day: string) => {
      setWorkingHours((prev) => {
        const next = { ...prev }
        if (next[day]) {
          delete next[day]
        } else {
          next[day] = { open: '09:00', close: '18:00' }
        }
        return next
      })
    },
    [],
  )

  const handlePhotoUpload = useCallback(
    (files: File[]) => {
      if (files.length > 0) {
        photoMutation.mutate(files[0])
      }
    },
    [photoMutation],
  )

  if (profileQuery.isLoading) {
    return (
      <div className="space-y-6">
        <Skeleton variant="text" lines={2} />
        <Skeleton variant="card" className="h-64" />
        <Skeleton variant="card" className="h-48" />
      </div>
    )
  }

  const profile = profileQuery.data

  if (!profile) {
    return (
      <div className="text-center py-12">
        <p className="text-content-secondary">Unable to load profile data.</p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-content-heading">
            Business Profile
          </h1>
          <p className="text-sm text-content-secondary mt-1">
            Manage your business details and operating hours
          </p>
        </div>
        {!isEditing && (
          <Button variant="secondary" onClick={startEditing} className="self-start sm:self-auto">
            <Pencil className="h-4 w-4" />
            Edit Profile
          </Button>
        )}
      </div>

      {/* Business Details Card */}
      <Card>
        <Card.Header>
          <div className="flex items-center gap-2">
            <Building2 className="h-5 w-5 text-content-secondary" />
            <h2 className="text-lg font-semibold text-content-heading">
              Business Details
            </h2>
          </div>
        </Card.Header>
        <Card.Body>
          {isEditing ? (
            <form
              onSubmit={form.handleSubmit(handleSave)}
              className="space-y-4"
            >
              <Input
                label="Business Name"
                required
                error={form.formState.errors.business_name?.message}
                {...form.register('business_name')}
              />
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Input
                  label="City"
                  required
                  error={form.formState.errors.city?.message}
                  {...form.register('city')}
                />
                <Input
                  label="Phone"
                  required
                  error={form.formState.errors.phone?.message}
                  {...form.register('phone')}
                />
              </div>
              <Input
                label="Address"
                required
                error={form.formState.errors.address?.message}
                {...form.register('address')}
              />
              <Input
                label="Email"
                type="email"
                error={form.formState.errors.email?.message}
                {...form.register('email')}
              />
              <Textarea
                label="Description"
                placeholder="Describe your service center..."
                error={form.formState.errors.description?.message}
                {...form.register('description')}
              />
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Input
                  label="Number of Bays"
                  required
                  type="number"
                  error={form.formState.errors.bay_count?.message}
                  {...form.register('bay_count', { valueAsNumber: true })}
                />
                <Input
                  label="Pickup Radius (km)"
                  type="number"
                  error={form.formState.errors.pickup_radius_km?.message}
                  {...form.register('pickup_radius_km', { valueAsNumber: true })}
                />
              </div>

              {updateMutation.isError && (
                <p className="text-sm text-error">
                  Failed to update profile. Please try again.
                </p>
              )}

              <div className="flex items-center gap-3 pt-2">
                <Button
                  type="submit"
                  variant="primary"
                  loading={updateMutation.isPending}
                >
                  <Save className="h-4 w-4" />
                  Save Changes
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => setIsEditing(false)}
                  disabled={updateMutation.isPending}
                >
                  Cancel
                </Button>
              </div>
            </form>
          ) : (
            <div className="space-y-5">
              {/* Top stats row */}
              <div className="flex items-center gap-6 flex-wrap">
                <KycStatusDisplay status={profile.kyc_status} />
                {profile.rating_score && (
                  <div className="flex items-center gap-1.5">
                    <Star className="h-4 w-4 text-warning fill-warning" />
                    <span className="text-sm font-semibold text-content-heading">
                      {parseFloat(profile.rating_score).toFixed(1)}
                    </span>
                    <span className="text-xs text-content-muted">
                      ({profile.review_count} reviews)
                    </span>
                  </div>
                )}
              </div>

              {/* Details grid */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <InfoRow
                  icon={<Building2 className="h-4 w-4" />}
                  label="Business Name"
                  value={profile.business_name}
                />
                <InfoRow
                  icon={<MapPin className="h-4 w-4" />}
                  label="City"
                  value={profile.city}
                />
                <InfoRow
                  icon={<MapPin className="h-4 w-4" />}
                  label="Address"
                  value={profile.address}
                />
                <InfoRow
                  icon={<Phone className="h-4 w-4" />}
                  label="Phone"
                  value={profile.phone}
                />
                {profile.email && (
                  <InfoRow
                    icon={<Mail className="h-4 w-4" />}
                    label="Email"
                    value={profile.email}
                  />
                )}
                <InfoRow
                  label="Service Bays"
                  value={String(profile.bay_count)}
                />
                {profile.pickup_radius_km !== null && (
                  <InfoRow
                    label="Pickup Radius"
                    value={`${profile.pickup_radius_km} km`}
                  />
                )}
                {profile.gst_number && (
                  <InfoRow label="GST Number" value={profile.gst_number} />
                )}
              </div>

              {profile.description && (
                <div>
                  <p className="text-xs text-content-muted mb-1">Description</p>
                  <p className="text-sm text-content-body">{profile.description}</p>
                </div>
              )}
            </div>
          )}
        </Card.Body>
      </Card>

      {/* Operating Hours Card */}
      <Card>
        <Card.Header>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Clock className="h-5 w-5 text-content-secondary" />
              <h2 className="text-lg font-semibold text-content-heading">
                Operating Hours
              </h2>
            </div>
            {!editingHours && (
              <Button size="sm" variant="secondary" onClick={startEditingHours}>
                <Pencil className="h-3.5 w-3.5" />
                Edit
              </Button>
            )}
          </div>
        </Card.Header>
        <Card.Body>
          {editingHours ? (
            <div className="space-y-4">
              {DAYS_OF_WEEK.map(({ key, label }) => {
                const isActive = !!workingHours[key]
                return (
                  <div
                    key={key}
                    className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-4 py-2"
                  >
                    <button
                      type="button"
                      onClick={() => toggleDay(key)}
                      className={cn(
                        'w-24 text-left text-sm font-medium transition-colors duration-150',
                        isActive ? 'text-content-heading' : 'text-content-muted line-through',
                      )}
                    >
                      {label}
                    </button>
                    {isActive ? (
                      <div className="flex items-center gap-2">
                        <input
                          type="time"
                          value={workingHours[key]?.open ?? '09:00'}
                          onChange={(e) => handleHourChange(key, 'open', e.target.value)}
                          className={cn(
                            'rounded-md px-2 py-1.5 text-sm',
                            'bg-surface-input text-content-body border border-border',
                            'focus:outline-none focus:ring-2 focus:ring-brand',
                          )}
                        />
                        <span className="text-content-muted text-sm">to</span>
                        <input
                          type="time"
                          value={workingHours[key]?.close ?? '18:00'}
                          onChange={(e) => handleHourChange(key, 'close', e.target.value)}
                          className={cn(
                            'rounded-md px-2 py-1.5 text-sm',
                            'bg-surface-input text-content-body border border-border',
                            'focus:outline-none focus:ring-2 focus:ring-brand',
                          )}
                        />
                        <button
                          type="button"
                          onClick={() => toggleDay(key)}
                          className="p-1 text-content-muted hover:text-error transition-colors duration-150"
                          aria-label={`Remove ${label}`}
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => toggleDay(key)}
                        className="text-xs text-brand hover:underline"
                      >
                        <Plus className="inline h-3 w-3 mr-0.5" />
                        Add hours
                      </button>
                    )}
                  </div>
                )
              })}

              {hoursMutation.isError && (
                <p className="text-sm text-error">
                  Failed to save operating hours. Please try again.
                </p>
              )}

              <div className="flex items-center gap-3 pt-2">
                <Button
                  variant="primary"
                  onClick={() => hoursMutation.mutate(workingHours)}
                  loading={hoursMutation.isPending}
                >
                  <Save className="h-4 w-4" />
                  Save Hours
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => setEditingHours(false)}
                  disabled={hoursMutation.isPending}
                >
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div className="space-y-2">
              {!profile.working_hours ||
              Object.keys(profile.working_hours).length === 0 ? (
                <p className="text-sm text-content-muted py-4 text-center">
                  No operating hours set. Click Edit to configure your schedule.
                </p>
              ) : (
                DAYS_OF_WEEK.map(({ key, label }) => {
                  const hours = profile.working_hours?.[key]
                  return (
                    <div
                      key={key}
                      className="flex items-center justify-between py-1.5"
                    >
                      <span
                        className={cn(
                          'text-sm font-medium',
                          hours
                            ? 'text-content-heading'
                            : 'text-content-muted',
                        )}
                      >
                        {label}
                      </span>
                      {hours ? (
                        <span className="text-sm text-content-body">
                          {hours.open} - {hours.close}
                        </span>
                      ) : (
                        <span className="text-xs text-content-muted">Closed</span>
                      )}
                    </div>
                  )
                })
              )}
            </div>
          )}
        </Card.Body>
      </Card>

      {/* Profile Photo Card */}
      <Card>
        <Card.Header>
          <h2 className="text-lg font-semibold text-content-heading">
            Profile Photo
          </h2>
        </Card.Header>
        <Card.Body>
          <div className="flex flex-col sm:flex-row items-start gap-6">
            {profile.photos.length > 0 && (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 flex-1 w-full">
                {profile.photos.map((url, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg overflow-hidden border border-border aspect-square bg-surface-subtle"
                  >
                    <img
                      src={url}
                      alt={`Business photo ${idx + 1}`}
                      className="w-full h-full object-cover"
                    />
                  </div>
                ))}
              </div>
            )}
            <div className="w-full sm:max-w-xs">
              <FileUpload
                label="Upload Photo"
                accept="image/*"
                maxFiles={1}
                maxSizeMB={5}
                onChange={handlePhotoUpload}
              />
              {photoMutation.isPending && (
                <p className="text-xs text-content-muted mt-2">Uploading...</p>
              )}
              {photoMutation.isError && (
                <p className="text-xs text-error mt-2">Upload failed. Try again.</p>
              )}
            </div>
          </div>
        </Card.Body>
      </Card>
    </div>
  )
}

function InfoRow({
  icon,
  label,
  value,
}: {
  icon?: React.ReactNode
  label: string
  value: string
}) {
  return (
    <div className="flex items-start gap-2">
      {icon && <span className="text-content-muted mt-0.5 shrink-0">{icon}</span>}
      <div>
        <p className="text-xs text-content-muted">{label}</p>
        <p className="text-sm font-medium text-content-body">{value}</p>
      </div>
    </div>
  )
}
