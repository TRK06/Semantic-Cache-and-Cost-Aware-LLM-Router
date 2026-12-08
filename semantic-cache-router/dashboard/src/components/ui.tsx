import { useEffect, useId, type HTMLAttributes, type ReactNode } from 'react';
import { AlertCircle, Check, Copy, Loader2, X } from 'lucide-react';

export function money(value: number | null | undefined,digits?: number): string {
  if (value===null || value===undefined || !Number.isFinite(value)) return 'Not available';
  const maximum=digits ?? (Math.abs(value)>=1 ? 2 : 6);
  return new Intl.NumberFormat(undefined,{style:'currency',currency:'USD',maximumFractionDigits:maximum,minimumFractionDigits:Math.min(2,maximum)}).format(value);
}

export function numberText(value: number | null | undefined,digits=0): string {
  if (value===null || value===undefined || !Number.isFinite(value)) return 'Not available';
  return new Intl.NumberFormat(undefined,{maximumFractionDigits:digits}).format(value);
}

export function compactNumber(value: number | null | undefined): string {
  if (value===null || value===undefined || !Number.isFinite(value)) return 'Not available';
  return new Intl.NumberFormat(undefined,{notation:'compact',maximumFractionDigits:1}).format(value);
}

export function percent(value: number | null | undefined,digits=1): string {
  if (value===null || value===undefined || !Number.isFinite(value)) return 'Not available';
  const normalized=Math.abs(value)<=1 ? value*100 : value;
  return `${new Intl.NumberFormat(undefined,{maximumFractionDigits:digits}).format(normalized)}%`;
}

export function ms(value: number | null | undefined): string {
  if (value===null || value===undefined || !Number.isFinite(value)) return 'Not available';
  return `${new Intl.NumberFormat(undefined,{maximumFractionDigits:value>=100 ? 0 : 1}).format(value)} ms`;
}

export function timestamp(value: string | number | null | undefined): string {
  if (value===null || value===undefined || value==='') return 'Not available';
  const date=typeof value==='number' ? new Date(value*1000) : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(date);
}

export function timeOnly(value: string | number | null | undefined): string {
  if (value===null || value===undefined) return '';
  const date=typeof value==='number' ? new Date(value*1000) : new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat(undefined,{hour:'2-digit',minute:'2-digit'}).format(date);
}

export function dateOnly(value: string | number | null | undefined): string {
  if (value===null || value===undefined) return 'Not available';
  const date=typeof value==='number' ? new Date(value*1000) : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric'}).format(date);
}

export function kebab(input: string): string {
  return input.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
}

export type Tone='neutral' | 'green' | 'amber' | 'red' | 'blue' | 'violet' | 'cyan';

export function StatusBadge({label,tone='neutral',dot=true}: {label: string;tone?: Tone;dot?: boolean}) {
  return <span className={`status-badge tone-${tone}`}>{dot && <span className="status-badge-dot" />}{label}</span>;
}

export function statusTone(status: string | null | undefined): Tone {
  switch ((status || '').toLowerCase()) {
    case 'connected': case 'ok': case 'success': case 'healthy': return 'green';
    case 'disabled': return 'neutral';
    case 'configuration_required': case 'degraded': case 'budget_exceeded': case 'coalescing_timeout': return 'amber';
    case 'unavailable': case 'error': case 'failed': case 'invalid': return 'red';
    default: return 'blue';
  }
}

export function Spinner({label='Loading'}: {label?: string}) {
  return <span className="spinner" role="status" aria-label={label}><Loader2 size={16} className="spin" /></span>;
}

export function LoadingBlock({label='Loading data'}: {label?: string}) {
  return <div className="loading-block" role="status"><Spinner /><span>{label}</span></div>;
}

export function ErrorState({title='Could not load data',message,onRetry}: {title?: string;message: string;onRetry?: () => void}) {
  return <div className="state-box error-state" role="alert">
    <span className="state-icon"><AlertCircle size={18} /></span>
    <div><strong>{title}</strong><p>{message}</p></div>
    {onRetry && <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>Retry</button>}
  </div>;
}

export function EmptyState({icon,title,description,action}: {icon?: ReactNode;title: string;description?: string;action?: ReactNode}) {
  return <div className="state-box empty-state">
    {icon && <span className="state-icon">{icon}</span>}
    <div><strong>{title}</strong>{description && <p>{description}</p>}</div>
    {action}
  </div>;
}

export function Card({children,className='',...rest}: {children: ReactNode;className?: string} & HTMLAttributes<HTMLDivElement>) {
  return <section className={`card ${className}`} {...rest}>{children}</section>;
}

export function CardHeading({title,subtitle,action}: {title: string;subtitle?: string;action?: ReactNode}) {
  return <div className="card-heading">
    <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
    {action}
  </div>;
}

export function MetricCard({label,value,note,icon,tone='blue'}: {label: string;value: string;note?: string;icon?: ReactNode;tone?: Tone}) {
  return <article className={`metric-card tone-${tone}`}>
    <div className="metric-card-top"><span>{label}</span>{icon && <span className="metric-icon">{icon}</span>}</div>
    <strong className={value==='Not available' ? 'muted-value' : ''}>{value}</strong>
    {note && <small>{note}</small>}
  </article>;
}

export function CopyButton({text,label='Copy'}: {text: string;label?: string}) {
  return <button type="button" className="icon-button" aria-label={`${label} to clipboard`} title={label}
    onClick={async () => {
      try { await navigator.clipboard.writeText(text); } catch { /* clipboard may be unavailable */ }
    }}>
    <Copy size={14} />
  </button>;
}

export function CopyResponseButton({text}: {text: string}) {
  return <CopyButton text={text} label="Copy response" />;
}

export function ConfirmDialog({open,title,description,confirmLabel='Confirm',danger=false,onConfirm,onCancel,busy=false}: {
  open: boolean;title: string;description: string;confirmLabel?: string;danger?: boolean;
  onConfirm: () => void;onCancel: () => void;busy?: boolean;
}) {
  return <Modal open={open} title={title} onClose={onCancel} footer={
    <>
      <button type="button" className="btn btn-secondary" onClick={onCancel} disabled={busy}>Cancel</button>
      <button type="button" className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`} onClick={onConfirm} disabled={busy}>
        {busy && <Spinner label="Working" />}{confirmLabel}
      </button>
    </>
  }>
    <p className="dialog-description">{description}</p>
  </Modal>;
}

export function Modal({open,title,onClose,children,footer,size='normal'}: {
  open: boolean;title: string;onClose: () => void;children: ReactNode;footer?: ReactNode;size?: 'normal'|'wide';
}) {
  const titleId=useId();
  useEffect(() => {
    if (!open) return;
    const handler=(event: KeyboardEvent) => { if (event.key==='Escape') onClose(); };
    window.addEventListener('keydown',handler);
    return () => window.removeEventListener('keydown',handler);
  },[open,onClose]);
  if (!open) return null;
  return <div className="overlay" role="presentation" onMouseDown={(event) => { if (event.target===event.currentTarget) onClose(); }}>
    <div className={`modal ${size==='wide' ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <header className="modal-header"><h2 id={titleId}>{title}</h2>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close dialog"><X size={16} /></button>
      </header>
      <div className="modal-body">{children}</div>
      {footer && <footer className="modal-footer">{footer}</footer>}
    </div>
  </div>;
}

export function Drawer({open,title,subtitle,onClose,children}: {
  open: boolean;title: string;subtitle?: string;onClose: () => void;children: ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const handler=(event: KeyboardEvent) => { if (event.key==='Escape') onClose(); };
    window.addEventListener('keydown',handler);
    return () => window.removeEventListener('keydown',handler);
  },[open,onClose]);
  if (!open) return null;
  return <div className="drawer-overlay" role="presentation" onMouseDown={(event) => { if (event.target===event.currentTarget) onClose(); }}>
    <aside className="drawer" role="dialog" aria-modal="true" aria-label={title}>
      <header className="drawer-header">
        <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close panel"><X size={16} /></button>
      </header>
      <div className="drawer-body">{children}</div>
    </aside>
  </div>;
}

export function InlineNote({children,tone='neutral'}: {children: ReactNode;tone?: Tone}) {
  return <div className={`inline-note tone-${tone}`}>{children}</div>;
}

export function SuccessCheck({show}: {show: boolean}) {
  if (!show) return null;
  return <span className="success-check"><Check size={13} /></span>;
}
