import { useState, type FormEvent } from 'react'
import { authSession } from './authSession'
import './AuthForm.css'

interface NewPasswordFormProps {
  submitLabel: string
  onSaved?: () => void
}

export function NewPasswordForm({ submitLabel, onSaved }: NewPasswordFormProps) {
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (password !== repeated) {
      setError('The two passwords are different.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await authSession.updatePassword(password)
      setPassword('')
      setRepeated('')
      onSaved?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the password.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form className="auth-form" onSubmit={handleSubmit}>
      <label>
        New password
        <input
          type="password"
          required
          minLength={6}
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </label>
      <label>
        New password again
        <input
          type="password"
          required
          autoComplete="new-password"
          value={repeated}
          onChange={(e) => setRepeated(e.target.value)}
        />
      </label>
      {error && (
        <p className="auth-form__error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="button button--action" disabled={submitting}>
        {submitting ? 'Saving…' : submitLabel}
      </button>
    </form>
  )
}
