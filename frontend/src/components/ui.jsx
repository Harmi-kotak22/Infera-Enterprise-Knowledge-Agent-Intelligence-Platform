import {
  AlertCircle,
  CheckCircle2,
  Info,
  LoaderCircle,
  X,
} from 'lucide-react'
import {
  useEffect,
  useId,
  useRef,
  useState,
} from 'react'
import { ToastContext } from './ToastContext'

export function Button({
  children,
  variant = 'primary',
  size = 'default',
  loading = false,
  className = '',
  disabled,
  type = 'button',
  ...props
}) {
  return (
    <button
      className={`button button-${variant} button-${size} ${className}`.trim()}
      disabled={disabled || loading}
      type={type}
      {...props}
    >
      {loading ? <LoaderCircle aria-hidden="true" className="button-spinner" /> : null}
      {children}
    </button>
  )
}

export function Input({ label, error, hint, id, className = '', ...props }) {
  const generatedId = useId()
  const inputId = id || generatedId
  const messageId = `${inputId}-message`
  return (
    <div className={`field ${className}`.trim()}>
      {label ? <label htmlFor={inputId}>{label}</label> : null}
      <input
        id={inputId}
        aria-invalid={Boolean(error)}
        aria-describedby={error || hint ? messageId : undefined}
        className={`text-input${error ? ' input-error' : ''}`}
        {...props}
      />
      {error || hint ? (
        <span
          className={error ? 'field-message field-message-error' : 'field-message'}
          id={messageId}
        >
          {error || hint}
        </span>
      ) : null}
    </div>
  )
}

export function Select({ label, id, children, className = '', ...props }) {
  const generatedId = useId()
  const selectId = id || generatedId
  return (
    <div className={`field ${className}`.trim()}>
      {label ? <label htmlFor={selectId}>{label}</label> : null}
      <select className="select-input" id={selectId} {...props}>
        {children}
      </select>
    </div>
  )
}

export function Card({ children, className = '', ...props }) {
  return (
    <section className={`card ${className}`.trim()} {...props}>
      {children}
    </section>
  )
}

export function Badge({ children, variant = 'neutral', className = '' }) {
  return (
    <span className={`badge badge-${variant} ${className}`.trim()}>
      {children}
    </span>
  )
}

export function Avatar({ name, email, size = 'default', className = '' }) {
  const source = name?.trim() || email?.trim() || 'U'
  const initials = source
    .split(/[\s@._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()
  return (
    <span
      aria-label={name || email || 'User'}
      className={`avatar avatar-${size} ${className}`.trim()}
      role="img"
    >
      {initials || 'U'}
    </span>
  )
}

export function Spinner({ label = 'Loading', size = 'default' }) {
  return (
    <span className={`spinner spinner-${size}`} role="status">
      <LoaderCircle aria-hidden="true" />
      <span className="sr-only">{label}</span>
    </span>
  )
}

export function Skeleton({ className = '', width, height }) {
  return (
    <span
      aria-hidden="true"
      className={`skeleton ${className}`.trim()}
      style={{ width, height }}
    />
  )
}

export function EmptyState({
  icon: Icon = Info,
  title,
  message,
  action,
  className = '',
}) {
  return (
    <div className={`empty-state ${className}`.trim()}>
      <span className="empty-state-icon">
        <Icon aria-hidden="true" size={20} />
      </span>
      <h3>{title}</h3>
      {message ? <p>{message}</p> : null}
      {action}
    </div>
  )
}

export function ErrorState({
  title = 'Something went wrong',
  message,
  onRetry,
  className = '',
}) {
  return (
    <div className={`error-state ${className}`.trim()} role="alert">
      <AlertCircle aria-hidden="true" size={20} />
      <div>
        <h3>{title}</h3>
        {message ? <p>{message}</p> : null}
      </div>
      {onRetry ? (
        <Button onClick={onRetry} size="small" variant="secondary">
          Try again
        </Button>
      ) : null}
    </div>
  )
}

export function Table({ children, className = '' }) {
  return (
    <div className={`table-scroll ${className}`.trim()}>
      <table className="data-table">{children}</table>
    </div>
  )
}

export function Modal({
  open,
  title,
  description,
  onClose,
  children,
  footer,
  className = '',
}) {
  const titleId = useId()
  const descriptionId = useId()

  useEffect(() => {
    if (!open) {
      return undefined
    }
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose()
      }
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [onClose, open])

  if (!open) {
    return null
  }

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose()
        }
      }}
    >
      <section
        aria-describedby={description ? descriptionId : undefined}
        aria-labelledby={titleId}
        aria-modal="true"
        className={`modal ${className}`.trim()}
        role="dialog"
      >
        <header className="modal-header">
          <div>
            <h2 id={titleId}>{title}</h2>
            {description ? <p id={descriptionId}>{description}</p> : null}
          </div>
          <button
            aria-label="Close dialog"
            className="icon-button"
            onClick={onClose}
            type="button"
          >
            <X aria-hidden="true" size={18} />
          </button>
        </header>
        <div className="modal-content">{children}</div>
        {footer ? <footer className="modal-footer">{footer}</footer> : null}
      </section>
    </div>
  )
}

export function Dropdown({ trigger, children, align = 'right' }) {
  const dropdownRef = useRef(null)
  useEffect(() => {
    const closeOnOutsideClick = (event) => {
      if (!dropdownRef.current?.contains(event.target)) {
        dropdownRef.current?.removeAttribute('open')
      }
    }
    document.addEventListener('pointerdown', closeOnOutsideClick)
    return () => document.removeEventListener('pointerdown', closeOnOutsideClick)
  }, [])

  return (
    <details className={`dropdown dropdown-${align}`} ref={dropdownRef}>
      <summary>{trigger}</summary>
      <div
        className="dropdown-panel"
        onClick={(event) => {
          if (event.target.closest('a, button')) {
            dropdownRef.current?.removeAttribute('open')
          }
        }}
      >
        {children}
      </div>
    </details>
  )
}

function ToastItem({ toast, onDismiss }) {
  useEffect(() => {
    const timer = window.setTimeout(() => onDismiss(toast.id), 4500)
    return () => window.clearTimeout(timer)
  }, [onDismiss, toast.id])

  const Icon =
    toast.tone === 'success'
      ? CheckCircle2
      : toast.tone === 'error'
        ? AlertCircle
        : Info

  return (
    <div
      className={`toast toast-${toast.tone}`}
      role={toast.tone === 'error' ? 'alert' : 'status'}
    >
      <Icon aria-hidden="true" size={18} />
      <span>{toast.message}</span>
      <button
        aria-label="Dismiss notification"
        className="toast-dismiss"
        onClick={() => onDismiss(toast.id)}
        type="button"
      >
        <X aria-hidden="true" size={16} />
      </button>
    </div>
  )
}

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([])
  const nextId = useRef(0)
  const dismiss = (id) => {
    setToasts((current) => current.filter((toast) => toast.id !== id))
  }
  const notify = (message, tone = 'success') => {
    const id = ++nextId.current
    setToasts((current) => [...current, { id, message, tone }])
    return id
  }

  return (
    <ToastContext.Provider value={notify}>
      {children}
      <div aria-live="polite" className="toast-stack">
        {toasts.map((toast) => (
          <ToastItem key={toast.id} onDismiss={dismiss} toast={toast} />
        ))}
      </div>
    </ToastContext.Provider>
  )
}
