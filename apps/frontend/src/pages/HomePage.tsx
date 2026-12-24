import { ArrowRight, CalendarClock, CircleHelp, FileText, MapPin, MessageCircle, MessageSquareText } from "lucide-react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, type User } from "../services/api";
import { ErrorState, Loading } from "../components/States";
import { CAMPUS_URL } from "../app/Shell";

type Dashboard = {
  profile: { full_name: string; group: string | null; program?: string | null; course?: number | null };
  schedule: { id: string; subject: string; teacher?: string; room?: string; starts_at: string; test_data: boolean }[];
  deadlines: { id: string; title: string; subject: string; due_at: string; test_data: boolean }[];
  tickets: { id: string; subject: string; status: string; updated_at: string }[];
};
const dateTime = (value: string) => new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(value));

const features: { to: string; icon: typeof MapPin; title: string; text: string; external?: boolean }[] = [
  { to: "/chat", icon: MessageSquareText, title: "Ассистент", text: "Отвечает по документам университета и показывает источники" },
  { to: CAMPUS_URL, icon: MapPin, title: "Кампус", text: "Карта, корпуса, аудитории и общежития", external: true },
  { to: "/documents", icon: FileText, title: "Документы и справки", text: "Инструкции, сроки и шаблоны заявлений" },
];

export function HomePage({ user }: { user?: User }) {
  return <>
    <section className="hero page-wrap">
      <div className="hero-copy">
        <h1 className="hero-title">ИИ-ассистент<br />для студентов<br /><span>Московского Политеха</span></h1>
        <p className="hero-lead">Ваш персональный помощник в учебе, навигации по кампусу и решении организационных вопросов</p>
        <div className="hero-actions">
          <Link to="/chat" className="button button-primary button-large"><MessageCircle size={22} strokeWidth={1.8} /> Начать чат</Link>
          <a href="#features" className="button button-soft button-large">Возможности</a>
        </div>
      </div>
      <div className="hero-art"><img src="/images/robot.png" alt="Дружелюбный робот-ассистент с ноутбуком" width={405} height={355} /></div>
    </section>

    <section id="features" className="page-wrap features">
      <h2 className="section-title">Что умеет цифровой кампус</h2>
      <div className="feature-grid">
        {features.map(({ to, icon: Icon, title, text, external }) => {
          const inner = <>
            <span className="list-icon"><Icon size={26} strokeWidth={1.6} /></span>
            <span className="list-text"><b>{title}</b><small>{text}</small></span>
            <ArrowRight size={22} className="list-arrow" />
          </>;
          return external
            ? <a key={to} href={to} target="_blank" rel="noopener noreferrer" className="list-card">{inner}</a>
            : <Link key={to} to={to} className="list-card">{inner}</Link>;
        })}
      </div>
    </section>

    {user && <MyCampus user={user} />}
  </>;
}

function MyCampus({ user }: { user: User }) {
  const query = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Dashboard>("/api/v1/dashboard") });
  const name = (query.data?.profile.full_name || user.full_name).split(" ")[0];
  return <section className="page-wrap dashboard">
    <div className="dashboard-head">
      <h2 className="section-title">Добро пожаловать, {name}</h2>
      {query.data && <p className="muted">{[query.data.profile.group, query.data.profile.program, query.data.profile.course ? `${query.data.profile.course} курс` : null].filter(Boolean).join(", ") || "Профиль студента"}</p>}
    </div>
    {query.isLoading && <Loading label="Загружаем ваш кабинет" />}
    {query.error && <ErrorState error={query.error} retry={() => void query.refetch()} />}
    {query.data && <>
      <div className="dashboard-grid">
        <div className="panel">
          <div className="panel-heading"><h2>Ближайшие занятия</h2><Link to="/schedule" className="text-link">Всё расписание <ArrowRight size={15} /></Link></div>
          {query.data.schedule.length ? <div className="timeline-list">{query.data.schedule.map((event) => <div className="timeline-item" key={event.id}>
            <time>{dateTime(event.starts_at)}</time><span className="timeline-dot" /><div><b>{event.subject}</b>
              <small>{[event.teacher, event.room].filter(Boolean).join(" · ") || "Подробности не указаны"}{event.test_data && <em className="test-tag">ТЕСТОВЫЕ ДАННЫЕ</em>}</small></div>
          </div>)}</div> : <p className="muted">Предстоящих занятий нет или группа не назначена.</p>}
        </div>
        <div className="panel">
          <div className="panel-heading"><h2>Дедлайны</h2><Link to="/deadlines" className="text-link">Все дедлайны <ArrowRight size={15} /></Link></div>
          {query.data.deadlines.length ? <div className="compact-list">{query.data.deadlines.map((deadline) => <div className="compact-item" key={deadline.id}>
            <span className="compact-date"><CalendarClock size={13} /> {dateTime(deadline.due_at)}</span><div><b>{deadline.title}</b><small>{deadline.subject}</small></div>
            {deadline.test_data && <em className="test-tag">ТЕСТ</em>}</div>)}</div>
            : <p className="muted">Ближайших сроков нет.</p>}
        </div>
      </div>
      <div className="panel ticket-summary">
        <div className="panel-heading"><h2><CircleHelp size={20} /> Последние обращения</h2><Link to="/tickets" className="text-link">Открыть обращения <ArrowRight size={15} /></Link></div>
        {query.data.tickets.length ? <div className="ticket-row-list">{query.data.tickets.map((ticket) => <Link className="ticket-row" key={ticket.id} to={`/tickets/${ticket.id}`}>
          <MessageCircle size={17} /><b>{ticket.subject}</b><span className={`status-pill status-${ticket.status}`}>{ticket.status}</span><small>{dateTime(ticket.updated_at)}</small>
        </Link>)}</div> : <p className="muted">Обращений пока нет.</p>}
      </div>
      <p className="data-disclaimer">Данные расписания и сроков отображаются из системы кампуса. Тестовые записи отмечены отдельно.</p>
    </>}
  </section>;
}
