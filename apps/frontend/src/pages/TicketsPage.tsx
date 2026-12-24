import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, MessageCircle, Send } from "lucide-react";
import { api, type User } from "../services/api";
import { EmptyState, ErrorState, Loading, PageTitle } from "../components/States";

type Ticket = { id: string; subject: string; category: string; status: string; user_id: string; user_name?: string | null; created_at: string; updated_at: string };
type TicketMessage = {
  id: string; author_id: string; author_name: string; author_role: string; content: string; created_at: string;
};
const statusNames: Record<string, string> = {
  new: "Новое", in_progress: "В обработке", waiting_student: "Ожидает ответа", resolved: "Решено", closed: "Закрыто",
};
const categoryNames: Record<string, string> = {
  study: "Учебный процесс", documents: "Документы", schedule: "Расписание", technical: "Технический вопрос", other: "Другое",
};
const fmt = (date: string) => new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(date));

export function TicketsPage({ user }: { user: User }) {
  const [creating, setCreating] = useState(false);
  const [subject, setSubject] = useState("");
  const [category, setCategory] = useState("study");
  const [description, setDescription] = useState("");
  const [attachContext, setAttachContext] = useState(false);
  const [contextConversationId, setContextConversationId] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const client = useQueryClient();
  const navigate = useNavigate();
  const query = useQuery({ queryKey: ["tickets"], queryFn: () => api<Ticket[]>("/api/v1/tickets") });
  const conversations = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api<{ id: string; title: string }[]>("/api/v1/conversations"),
    enabled: creating && attachContext,
  });
  const contextConversation = useQuery({
    queryKey: ["conversation", contextConversationId],
    queryFn: () => api<{ title: string; messages: { role: string; content: string }[] }>(`/api/v1/conversations/${contextConversationId}`),
    enabled: creating && attachContext && Boolean(contextConversationId),
  });
  const create = useMutation({
    mutationFn: () => api<Ticket>("/api/v1/tickets", { method: "POST", body: JSON.stringify({
      subject, category, description,
      conversation_context: attachContext && contextConversation.data
        ? JSON.stringify({
          title: contextConversation.data.title,
          messages: contextConversation.data.messages.slice(-12).map((message) => ({
            role: message.role, content: message.content.slice(0, 600),
          })),
        })
        : null,
    }) }),
    onSuccess: async (ticket) => {
      await client.invalidateQueries({ queryKey: ["tickets"] });
      setCreating(false);
      setSubject("");
      setCategory("study");
      setDescription("");
      setAttachContext(false);
      setContextConversationId("");
      navigate(`/tickets/${ticket.id}`);
    },
    onError: (reason) => setErrorMessage(reason instanceof Error ? reason.message : "Ошибка создания обращения"),
  });
  const isStaff = user.role !== "student";

  function submit(event: FormEvent) {
    event.preventDefault();
    setErrorMessage("");
    create.mutate();
  }
  return <div className="page">
    <PageTitle eyebrow="СЛУЖБА ПОДДЕРЖКИ" title="Обращения" description={isStaff ? "Обращения студентов, требующие внимания." : "История обращений и ответы кураторов."}
      action={!isStaff && <button className="button button-primary" onClick={() => setCreating(!creating)}><MessageCircle size={17} /> Новое обращение</button>} />
    {creating && <form className="panel form-panel form-stack" onSubmit={submit}>
      <h2>Создать обращение</h2>
      <label>Тема<input value={subject} onChange={(event) => setSubject(event.target.value)} required minLength={3} maxLength={200} /></label>
      <label>Категория<select value={category} onChange={(event) => setCategory(event.target.value)}>
        <option value="study">Учебный процесс</option><option value="documents">Документы</option><option value="schedule">Расписание</option><option value="technical">Технический вопрос</option><option value="other">Другое</option>
      </select></label>
      <label>Подробно опишите вопрос<textarea rows={5} value={description} onChange={(event) => setDescription(event.target.value)} required minLength={5} maxLength={10000} /></label>
      <label className="checkbox-label"><input type="checkbox" checked={attachContext} onChange={(event) => setAttachContext(event.target.checked)} />
        Разрешаю передать контекст диалога в обращение</label>
      {attachContext && <label>Выберите диалог
        <select value={contextConversationId} onChange={(event) => setContextConversationId(event.target.value)}>
          <option value="">Не прикреплять диалог</option>
          {conversations.data?.map((conversation) => <option value={conversation.id} key={conversation.id}>{conversation.title}</option>)}
        </select>
        {contextConversation.error && <small className="inline-error">{contextConversation.error.message}</small>}
      </label>}
      {errorMessage && <div className="inline-error">{errorMessage}</div>}
      <div className="form-actions"><button type="button" className="button button-outline" onClick={() => setCreating(false)}>Отмена</button>
        <button className="button button-primary" disabled={create.isPending || (attachContext && contextConversation.isLoading)}>
          {create.isPending ? "Отправляем..." : "Отправить обращение"}</button></div>
    </form>}
    {query.isLoading && <Loading label="Загружаем обращения" />}
    {query.error && <ErrorState error={query.error} retry={() => void query.refetch()} />}
    {!query.isLoading && !query.error && !query.data?.length && <EmptyState title="Обращений пока нет" text="Создайте обращение, если нужна помощь сотрудника университета." />}
    <div className="ticket-list">{query.data?.map((ticket) => <Link key={ticket.id} to={`/tickets/${ticket.id}`} className="ticket-card panel">
      <div className="ticket-card-icon"><MessageCircle size={19} /></div><div className="ticket-card-main">
        <div className="ticket-card-title">{ticket.subject}</div><div className="muted small">
          {ticket.user_name ? `${ticket.user_name} · ` : ""}{categoryNames[ticket.category] ?? ticket.category} · Обновлено {fmt(ticket.updated_at)}
        </div>
      </div><span className={`status-pill status-${ticket.status}`}>{statusNames[ticket.status] ?? ticket.status}</span><ArrowRight size={17} />
    </Link>)}</div>
  </div>;
}

export function TicketDetailPage({ user }: { user: User }) {
  const { ticketId } = useParams();
  const [reply, setReply] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["ticket", ticketId], queryFn: () => api<Ticket & {
    context: string | null; messages: TicketMessage[];
  }>(`/api/v1/tickets/${ticketId}`), enabled: Boolean(ticketId) });
  const send = useMutation({
    mutationFn: () => api(`/api/v1/tickets/${ticketId}/messages`, { method: "POST", body: JSON.stringify({ content: reply }) }),
    onSuccess: async () => {
      setReply("");
      await Promise.all([client.invalidateQueries({ queryKey: ["ticket", ticketId] }), client.invalidateQueries({ queryKey: ["tickets"] })]);
    },
    onError: (reason) => setErrorMessage(reason instanceof Error ? reason.message : "Не удалось отправить ответ"),
  });
  const updateStatus = useMutation({
    mutationFn: (status: string) => api(`/api/v1/tickets/${ticketId}/status`, { method: "PATCH", body: JSON.stringify({ status }) }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["ticket", ticketId] });
      await client.invalidateQueries({ queryKey: ["tickets"] });
    },
    onError: (reason) => setErrorMessage(reason instanceof Error ? reason.message : "Не удалось изменить статус"),
  });
  if (query.isLoading) return <Loading label="Загружаем обращение" />;
  if (query.error || !query.data) return <ErrorState error={query.error ?? "Обращение не найдено"} retry={() => void query.refetch()} />;
  const ticket = query.data;
  const isClosed = ticket.status === "resolved" || ticket.status === "closed";
  const canReply = user.role !== "student" || ["in_progress", "waiting_student"].includes(ticket.status);
  const authorLabel = (message: TicketMessage) => {
    if (message.author_id === user.id) return "Вы";
    if (message.author_role === "student") return message.author_name ? `Студент: ${message.author_name}` : "Студент";
    return message.author_name ? `Сотрудник поддержки: ${message.author_name}` : "Сотрудник поддержки";
  };
  return <div className="page">
    <Link to="/tickets" className="back-link"><ArrowLeft size={16} /> Все обращения</Link>
    <PageTitle eyebrow={categoryNames[ticket.category] ?? ticket.category} title={ticket.subject} description={`Создано ${fmt(ticket.created_at)}`}
      action={<span className={`status-pill status-${ticket.status}`}>{statusNames[ticket.status]}</span>} />
    {user.role !== "student" && <div className="toolbar staff-toolbar">
      <span className="muted small">Изменить статус обращения</span>
      <select value={ticket.status} onChange={(event) => { setErrorMessage(""); updateStatus.mutate(event.target.value); }} disabled={updateStatus.isPending}>
        {Object.entries(statusNames).map(([value, name]) => <option value={value} key={value}>{name}</option>)}
      </select>
    </div>}
    <section className="panel conversation-panel">
      <div className="eyebrow">ИСТОРИЯ ПЕРЕПИСКИ</div>
      {ticket.messages.map((message) => <article className={`ticket-message ${message.author_id === user.id ? "own" : ""}`} key={message.id}>
        <div className="ticket-message-head"><b>{authorLabel(message)}</b><time>{fmt(message.created_at)}</time></div>
        <p>{message.content}</p>
      </article>)}
      {ticket.context && <div className="context-note"><b>Контекст диалога:</b> {ticket.context}</div>}
      {errorMessage && <div className="inline-error" role="alert">{errorMessage}</div>}
      {canReply && !isClosed ? <form className="reply-form" onSubmit={(event) => {
        event.preventDefault(); setErrorMessage(""); send.mutate();
      }}>
        <textarea rows={3} value={reply} onChange={(event) => setReply(event.target.value)} placeholder="Напишите ответ..." required maxLength={10000} />
        <button className="button button-primary" disabled={!reply.trim() || send.isPending}><Send size={16} />{send.isPending ? "Отправляем..." : "Отправить"}</button>
      </form> : <p className="muted small">
        {isClosed ? "Обращение закрыто." : user.role === "student" ? "Ожидает ответа сотрудника поддержки." : "Измените статус обращения, чтобы ответить."}
      </p>}
    </section>
  </div>;
}
