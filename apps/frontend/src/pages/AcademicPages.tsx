import { useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, CalendarDays, Clock3, MapPin } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { EmptyState, ErrorState, Loading, PageTitle } from "../components/States";

type ScheduleItem = { id: string; subject: string; teacher?: string; room?: string; starts_at: string; ends_at: string; test_data: boolean };
type DeadlineItem = { id: string; title: string; subject: string; description: string; due_at: string; resource_url?: string; test_data: boolean };
const fmtTime = (value: string) => new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));

export function SchedulePage() {
  const [offset, setOffset] = useState(0);
  const [mode, setMode] = useState<"week" | "day">("week");
  const range = useMemo(() => {
    const now = new Date();
    const start = new Date(now);
    start.setDate(now.getDate() - ((now.getDay() + 6) % 7) + offset * 7);
    start.setHours(0, 0, 0, 0);
    const end = new Date(start);
    end.setDate(start.getDate() + (mode === "week" ? 7 : 1));
    return { start, end };
  }, [offset, mode]);
  const query = useQuery({
    queryKey: ["schedule", range.start.toISOString(), range.end.toISOString()],
    queryFn: () => api<ScheduleItem[]>(`/api/v1/schedule?start=${encodeURIComponent(range.start.toISOString())}&end=${encodeURIComponent(range.end.toISOString())}`),
  });
  const days = useMemo(() => {
    const count = mode === "week" ? 7 : 1;
    return Array.from({ length: count }, (_, index) => {
      const date = new Date(range.start);
      date.setDate(range.start.getDate() + index);
      return { date, items: (query.data ?? []).filter((item) => new Date(item.starts_at).toDateString() === date.toDateString()) };
    });
  }, [query.data, range.start, mode]);
  return <div className="page">
    <PageTitle eyebrow="УЧЕБНЫЙ ПРОЦЕСС" title="Расписание" description="Занятия, назначенные для вашей учебной группы." />
    <div className="toolbar">
      <div className="segmented">
        <button className={mode === "week" ? "selected" : ""} onClick={() => setMode("week")}>Неделя</button>
        <button className={mode === "day" ? "selected" : ""} onClick={() => setMode("day")}>День</button>
      </div>
      <div className="week-controls">
        <button className="icon-button" onClick={() => setOffset((value) => value - 1)} aria-label="Предыдущий период"><ArrowLeft size={17} /></button>
        <b>{range.start.toLocaleDateString("ru-RU", { day: "numeric", month: "short" })} — {new Date(range.end.getTime() - 86400000).toLocaleDateString("ru-RU", { day: "numeric", month: "short" })}</b>
        <button className="icon-button" onClick={() => setOffset((value) => value + 1)} aria-label="Следующий период"><ArrowRight size={17} /></button>
        <button className="button button-outline button-small" onClick={() => setOffset(0)}>Сегодня</button>
      </div>
    </div>
    {query.isLoading && <Loading label="Загружаем расписание" />}
    {query.error && <ErrorState error={query.error} retry={() => void query.refetch()} />}
    {!query.isLoading && !query.error && query.data?.length === 0 && <EmptyState title="Занятий не найдено" text="На выбранный период в системе нет опубликованных занятий для вашей группы." />}
    {!query.isLoading && !query.error && query.data && query.data.length > 0 && <div className={`schedule-grid ${mode === "day" ? "one-day" : ""}`}>
      {days.map(({ date, items }) => <section key={date.toISOString()} className="schedule-day">
        <h2><span>{date.toLocaleDateString("ru-RU", { weekday: "short" })}</span>{date.getDate()}<small>{date.toLocaleDateString("ru-RU", { month: "short" })}</small></h2>
        <div className="day-events">{items.map((item) => <article className="schedule-event" key={item.id}>
          <div className="event-time">{fmtTime(item.starts_at)}<span>{fmtTime(item.ends_at)}</span></div>
          <div className="event-marker" /><div className="event-info"><b>{item.subject}</b>
            <small>{item.teacher || "Преподаватель не указан"}</small>
            {item.room && <small className="event-room"><MapPin size={13} />{item.room}</small>}
            {item.test_data && <em className="test-tag">ТЕСТОВЫЕ ДАННЫЕ</em>}
          </div>
        </article>)}</div>
      </section>)}
    </div>}
  </div>;
}

export function DeadlinesPage() {
  const [filter, setFilter] = useState<"upcoming" | "all">("upcoming");
  const query = useQuery({
    queryKey: ["deadlines", filter],
    queryFn: () => api<DeadlineItem[]>(`/api/v1/deadlines?upcoming=${filter === "upcoming"}`),
  });
  return <div className="page">
    <PageTitle eyebrow="ВАЖНЫЕ СРОКИ" title="Дедлайны" description="Учебные задания и сроки сдачи для вашей группы." />
    <div className="toolbar"><div className="segmented">
      <button className={filter === "upcoming" ? "selected" : ""} onClick={() => setFilter("upcoming")}>Предстоящие</button>
      <button className={filter === "all" ? "selected" : ""} onClick={() => setFilter("all")}>Все сроки</button>
    </div><span className="muted small"><Clock3 size={14} /> Сначала ближайшие</span></div>
    {query.isLoading && <Loading label="Загружаем дедлайны" />}
    {query.error && <ErrorState error={query.error} retry={() => void query.refetch()} />}
    {!query.isLoading && !query.error && !query.data?.length && <EmptyState title="Дедлайнов пока нет" text="Новые сроки появятся здесь после публикации для вашей группы." />}
    <div className="deadline-list">{query.data?.map((item) => <article className="deadline-card panel" key={item.id}>
      <div className="deadline-date"><CalendarDays size={18} /><span>{new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short" }).format(new Date(item.due_at))}</span>
        <b>{fmtTime(item.due_at)}</b></div>
      <div className="deadline-content"><span className="eyebrow">{item.subject}</span><h2>{item.title}{item.test_data && <em className="test-tag">ТЕСТ</em>}</h2>
        <p>{item.description || "Дополнительное описание отсутствует."}</p>
        {item.resource_url && <a className="text-link" href={item.resource_url} target="_blank" rel="noreferrer">Открыть учебный ресурс <ArrowRight size={15} /></a>}
      </div>
    </article>)}</div>
  </div>;
}
