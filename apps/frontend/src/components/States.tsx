import { AlertCircle, LoaderCircle } from "lucide-react";

export function Loading({ label = "Загружаем данные" }: { label?: string }) {
  return <div className="state-card"><LoaderCircle className="spinner-icon" size={21} /><span>{label}</span></div>;
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const message = error instanceof Error ? error.message : "Не удалось загрузить данные";
  return <div className="state-card error-state"><AlertCircle size={20} /><span>{message}</span>
    {retry && <button className="button button-outline button-small" onClick={retry}>Повторить</button>}</div>;
}

export function EmptyState({ title, text, action }: { title: string; text: string; action?: React.ReactNode }) {
  return <div className="empty-state"><div className="empty-orbit">✳</div><h3>{title}</h3><p>{text}</p>{action}</div>;
}

export function PageTitle({ eyebrow, title, description, action }: {
  eyebrow?: string; title: string; description?: string; action?: React.ReactNode;
}) {
  return <div className="page-title-row"><div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}
    <h1>{title}</h1>{description && <p className="page-description">{description}</p>}</div>{action}</div>;
}
