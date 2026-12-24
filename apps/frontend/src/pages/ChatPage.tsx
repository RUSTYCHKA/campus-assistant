import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useLocation } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, ExternalLink, FileText, MessageSquareText, Plus, Send, Star, Trash2 } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, openDocumentFile } from "../services/api";
import { ErrorState, Loading } from "../components/States";
import { LogoMark } from "../components/Logo";

type Source = { id: string; document_id: string; index?: number; title: string; source: string; page: number | null; excerpt: string };
type Message = { id: string; role: "user" | "assistant"; content: string; status: string; sources: Source[]; rating?: number | null; created_at: string };
type Conversation = { id: string; title: string; archived: boolean; updated_at: string; messages?: Message[] };

const clock = (value: string) => new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));

/** Превращает ссылки-цитаты [1] и 【1】 в Markdown-ссылки, не затрагивая код и обычные ссылки. */
function linkifyCitations(content: string): string {
  return content
    .split(/(```[\s\S]*?```|`[^`\n]*`)/g)
    .map((part, index) => index % 2 === 1 ? part : part.replace(
      /【(\d+)】|\[(\d+)\](?!\s*\()/g,
      (_match, fullWidth: string | undefined, plain: string | undefined) => {
        const number = fullWidth ?? plain ?? "";
        return `[${number}](#source-${number})`;
      },
    ))
    .join("");
}

export function ChatPage() {
  const location = useLocation();
  const [activeId, setActiveId] = useState<string>();
  const [text, setText] = useState((location.state as { prefill?: string } | null)?.prefill ?? "");
  const [source, setSource] = useState<Source | null>(null);
  const [sourceError, setSourceError] = useState("");
  const [openingSource, setOpeningSource] = useState(false);
  const [notice, setNotice] = useState("");
  const [copiedId, setCopiedId] = useState<string>();
  const [pending, setPending] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const client = useQueryClient();
  const list = useQuery({ queryKey: ["conversations"], queryFn: () => api<Conversation[]>("/api/v1/conversations") });
  const detail = useQuery({
    queryKey: ["conversation", activeId],
    queryFn: () => api<Conversation>(`/api/v1/conversations/${activeId}`),
    enabled: Boolean(activeId),
  });
  useEffect(() => {
    // Если пришли с готовым вопросом (раздел «Документы» или «Кампус»), начинаем новый диалог.
    if (!activeId && !(location.state as { prefill?: string } | null)?.prefill && list.data?.length) setActiveId(list.data[0].id);
  }, [activeId, list.data, location.state]);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [detail.data?.messages?.length, pending]);
  const messages = useMemo(() => detail.data?.messages ?? [], [detail.data]);

  const create = useMutation({
    mutationFn: () => api<Conversation>("/api/v1/conversations", { method: "POST", body: JSON.stringify({}) }),
    onSuccess: async (created) => {
      setActiveId(created.id);
      await client.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
  const send = useMutation({
    mutationFn: (content: string) => api<{ user_message: Message; assistant_message: Message }>(
      `/api/v1/conversations/${activeId}/messages`, { method: "POST", body: JSON.stringify({ content }) },
    ),
    onMutate: (content: string) => {
      setPending(content);
      setText("");
      setNotice("");
    },
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["conversation", activeId] }),
        client.invalidateQueries({ queryKey: ["conversations"] }),
      ]);
      setPending(null);
    },
    onError: (error, content) => {
      setPending(null);
      setText(content);
      setNotice(error instanceof Error ? error.message : "Не удалось отправить сообщение");
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/conversations/${id}`, { method: "DELETE" }),
    onSuccess: async (_, id) => {
      if (activeId === id) setActiveId(undefined);
      await client.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
  const clearAll = useMutation({
    mutationFn: async () => { await Promise.all((list.data ?? []).map((item) => api(`/api/v1/conversations/${item.id}`, { method: "DELETE" }))); },
    onSuccess: async () => { setActiveId(undefined); await client.invalidateQueries({ queryKey: ["conversations"] }); },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Не удалось очистить историю"),
  });
  const rate = useMutation({
    mutationFn: ({ messageId, rating }: { conversationId?: string; messageId: string; rating: number }) =>
      api(`/api/v1/messages/${messageId}/feedback`, { method: "POST", body: JSON.stringify({ rating }) }),
    onMutate: ({ conversationId, messageId, rating }) => {
      setNotice("");
      const queryKey = ["conversation", conversationId];
      client.setQueryData<Conversation>(queryKey, (current) => current ? {
        ...current,
        messages: current.messages?.map((message) => message.id === messageId ? { ...message, rating } : message),
      } : current);
    },
    onSuccess: () => setNotice("Спасибо за оценку ответа"),
    onError: (error, { conversationId }) => {
      setNotice(error instanceof Error ? error.message : "Не удалось сохранить оценку");
      void client.invalidateQueries({ queryKey: ["conversation", conversationId] });
    },
    onSettled: async (_data, _error, { conversationId }) => {
      await client.invalidateQueries({ queryKey: ["conversation", conversationId] });
    },
  });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const content = text.trim();
    if (!content || busy) return;
    if (!activeId) {
      setPending(content);
      setText("");
      setNotice("");
      try {
        const created = await create.mutateAsync();
        setActiveId(created.id);
        await client.invalidateQueries({ queryKey: ["conversations"] });
        await api(`/api/v1/conversations/${created.id}/messages`, { method: "POST", body: JSON.stringify({ content }) });
        await client.invalidateQueries({ queryKey: ["conversation", created.id] });
        await client.invalidateQueries({ queryKey: ["conversations"] });
      } catch (error) {
        setText(content);
        setNotice(error instanceof Error ? error.message : "Не удалось создать диалог");
      } finally {
        setPending(null);
      }
      return;
    }
    send.mutate(content);
  }

  async function copy(message: Message) {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopiedId(message.id);
      window.setTimeout(() => setCopiedId(undefined), 1600);
    } catch { setNotice("Не удалось скопировать ответ"); }
  }

  function showSource(item: Source) {
    setSourceError("");
    setOpeningSource(false);
    setSource(item);
  }

  function openCitation(message: Message, index: number) {
    const item = message.sources.find((entry) => entry.index === index) ?? message.sources[index - 1];
    if (item) showSource(item);
    else setNotice(`Источник [${index}] не найден среди подтверждённых фрагментов`);
  }

  async function openSourceDocument(item: Source) {
    setOpeningSource(true);
    setSourceError("");
    try {
      await openDocumentFile(item.document_id, item.page);
    } catch (error) {
      setSourceError(error instanceof Error ? error.message : "Не удалось открыть документ");
    } finally {
      setOpeningSource(false);
    }
  }

  const busy = send.isPending || create.isPending;

  return <div className="chat-page page-wrap">
    <div className="chat-layout">
      <aside className="chat-history">
        <div className="chat-brand"><LogoMark size={34} /><h1>Ассистент</h1></div>
        <button className="button button-primary button-wide button-large" onClick={() => { setText(""); create.mutate(); }} disabled={create.isPending}><Plus size={20} /> Новый чат</button>
        <div className="history-title">История</div>
        <div className="history-scroll">
          {list.isLoading && <Loading label="Загружаем историю" />}
          {list.error && <ErrorState error={list.error} retry={() => void list.refetch()} />}
          {!list.isLoading && !list.error && !list.data?.length && <p className="muted small history-empty">Здесь появятся ваши диалоги.</p>}
          {list.data?.map((item) => <div key={item.id} className={`history-item ${activeId === item.id ? "selected" : ""}`}>
            <button onClick={() => setActiveId(item.id)} aria-current={activeId === item.id}><MessageSquareText size={22} strokeWidth={1.6} /><span>{item.title}</span></button>
            <button className="icon-button history-delete" onClick={() => {
              if (window.confirm("Удалить этот диалог и его сообщения?")) remove.mutate(item.id);
            }} aria-label="Удалить диалог"><Trash2 size={15} /></button>
          </div>)}
        </div>
        <button className="clear-history" disabled={!list.data?.length || clearAll.isPending} onClick={() => {
          if (window.confirm("Удалить все диалоги? Это действие нельзя отменить.")) clearAll.mutate();
        }}><Trash2 size={22} strokeWidth={1.6} /> Очистить историю</button>
      </aside>

      <section className="chat-main">
        {detail.isLoading && activeId ? <Loading label="Загружаем переписку" /> : detail.error ? <ErrorState error={detail.error} retry={() => void detail.refetch()} /> :
          messages.length === 0 && !pending ? <div className="chat-empty">
            <img src="/images/assistant-avatar.png" alt="" width={84} height={84} />
            <h2>С чего начнём?</h2>
            <p>Спросите о правилах, документах или учебных сроках. Для актуального расписания ассистент проверит данные вашей группы.</p>
          </div> :
          <div className="message-list">{messages.map((message) => <article key={message.id} className={`message message-${message.role}`}>
            {message.role === "assistant" && <img className="message-avatar" src="/images/assistant-avatar.png" alt="Ассистент" width={52} height={52} />}
            <div className="message-bubble">
              <div className="message-text">
                {message.role === "assistant"
                  ? <ReactMarkdown
                      remarkPlugins={[remarkGfm]}
                      components={{
                        a: ({ href, children }) => {
                          if (href?.startsWith("#source-")) {
                            const index = Number(href.slice("#source-".length));
                            return <button type="button" className="citation-link" title={`Открыть источник [${index}]`}
                              onClick={() => openCitation(message, index)}>{children}</button>;
                          }
                          return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
                        },
                      }}
                    >{linkifyCitations(message.content)}</ReactMarkdown>
                  : message.content}
              </div>
              {message.role === "assistant" && message.sources.length > 0 && <div className="sources-block">
                <span className="sources-label"><FileText size={14} /> Источники ({message.sources.length})</span>
                <div className="source-list">{message.sources.map((item, index) => <button key={item.id} className="source-chip" onClick={() => showSource(item)} title="Открыть источник">
                  <b className="source-index">[{item.index ?? index + 1}]</b><FileText size={14} /><span>{item.title}</span><small>{item.page ? `стр. ${item.page}` : "без страницы"}</small></button>)}</div>
              </div>}
              {message.role === "assistant" && (() => {
                const selectedRating = message.rating ?? 0;
                return <div className="rating-row">
                  <span>Был ли ответ полезен?</span>
                  {[1, 2, 3, 4, 5].map((rating) => <button key={rating} type="button"
                    className={`rating-button ${selectedRating >= rating ? "active" : ""}`}
                    onClick={() => rate.mutate({ conversationId: activeId, messageId: message.id, rating })}
                    aria-label={`Оценить на ${rating} из 5`}
                    aria-pressed={selectedRating === rating}
                    title={`${rating} из 5`}>
                    <Star size={15} fill={selectedRating >= rating ? "currentColor" : "none"} />
                  </button>)}
                  {selectedRating > 0 && <span className="rating-value">Ваша оценка: {selectedRating} из 5</span>}
                </div>;
              })()}
              <div className="message-foot"><time>{clock(message.created_at)}</time>
                {message.role === "assistant" && <button className="copy-button" onClick={() => void copy(message)} aria-label="Скопировать ответ">
                  {copiedId === message.id ? <Check size={17} /> : <Copy size={17} />}</button>}</div>
            </div>
          </article>)}{pending && <article className="message message-user"><div className="message-bubble"><div className="message-text">{pending}</div></div></article>}<div ref={endRef} /></div>}
        {busy && <div className="generating" role="status"><span className="typing-indicator"><i /><i /><i /></span> Ассистент проверяет доступные источники…</div>}
        {notice && <div className="chat-notice"><span>{notice}</span><button onClick={() => setNotice("")} aria-label="Закрыть">×</button></div>}
        <form className="chat-composer" onSubmit={submit}>
          <textarea value={text} onChange={(event) => setText(event.target.value)} placeholder="Напишите вопрос…" aria-label="Ваш вопрос"
            rows={1} maxLength={10000} onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void submit(event); }
            }} />
          <button type="submit" className="send-button" disabled={!text.trim() || busy} aria-label="Отправить сообщение"><Send size={26} strokeWidth={1.8} /></button>
        </form>
        <p className="composer-note">Ответы формируются по найденным материалам. Не вводите лишние персональные данные.</p>
      </section>
    </div>
    {source && <div className="modal-backdrop" role="presentation" onClick={() => setSource(null)}>
      <section className="source-modal" role="dialog" aria-modal="true" aria-labelledby="source-title" onClick={(event) => event.stopPropagation()}>
        <button className="modal-close" onClick={() => setSource(null)} aria-label="Закрыть">×</button>
        <h2 id="source-title">{source.title}</h2>
        <p className="muted">{source.source}{source.page ? ` · страница ${source.page}` : " · страница не указана"}</p>
        <blockquote>{source.excerpt}</blockquote>
        {sourceError && <div className="inline-error" role="alert">{sourceError}</div>}
        <div className="source-modal-actions">
          <button className="button button-primary" disabled={openingSource} onClick={() => void openSourceDocument(source)}>
            <ExternalLink size={16} /> {openingSource ? "Открываем…" : source.page ? `Открыть документ (стр. ${source.page})` : "Открыть документ"}
          </button>
          <button className="button button-outline" onClick={() => setSource(null)}><Check size={16} /> Понятно</button>
        </div>
      </section>
    </div>}
  </div>;
}
