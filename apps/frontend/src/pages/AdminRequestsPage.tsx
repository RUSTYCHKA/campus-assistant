import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, Coins, RefreshCw, Timer } from "lucide-react";
import { api } from "../services/api";
import { EmptyState, ErrorState, Loading, PageTitle } from "../components/States";

type SourceCount = { source: string; count: number; avg_total_ms: number | null };
type Summary = {
  hours: number;
  requests: number;
  errors: number;
  avg_total_ms: number | null;
  p50_total_ms: number | null;
  p95_total_ms: number | null;
  max_total_ms: number | null;
  avg_llm_ms: number | null;
  prompt_tokens: number;
  completion_tokens: number;
  cost_estimate: number;
  cost_currency: string;
  by_source: SourceCount[];
};
type RequestRow = {
  id: string;
  created_at: string;
  username: string;
  role: string;
  route: string | null;
  status: string;
  source: string | null;
  question: string;
  total_ms: number;
  llm_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  cost_estimate: number | null;
  cost_currency: string | null;
  cache_status: string | null;
  source_count: number | null;
  cited_count: number | null;
  citation_status: string | null;
  answer_chars: number | null;
  error_type: string | null;
  request_id: string | null;
};
type RequestDetail = RequestRow & {
  llm_model: string | null;
  stage_ms: Record<string, number | Record<string, number> | null>;
};
type ListResponse = { total: number; items: RequestRow[] };

const PAGE_SIZE = 50;
const periods = [
  { value: 1, label: "Последний час" },
  { value: 24, label: "Сутки" },
  { value: 168, label: "Неделя" },
  { value: 720, label: "Месяц" },
];
const sourceLabels: Record<string, string> = {
  llm: "Ответ LLM",
  cache: "Из кэша",
  dynamic: "Расписание и сроки",
  no_sources: "Нет источников",
  invalid_citations: "Неверные ссылки",
  error: "Ошибка",
  unknown: "Не указано",
};
const stageLabels: Record<string, string> = {
  graph_ms: "Граф всего",
  outside_graph_ms: "БД до и после графа",
  cache_ms: "Проверка кэша",
  retrieval_ms: "Поиск всего",
  llm_ms: "Запрос к LLM",
};
const retrievalLabels: Record<string, string> = {
  load_models: "Загрузка моделей",
  embed_query: "Эмбеддинг запроса",
  qdrant_dense: "Qdrant (dense)",
  access_filter: "Фильтр доступа",
  lexical_and_fusion: "Лексический поиск и слияние",
  rerank: "Переранжирование",
};

const dateFormat = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" });

function ms(value: number | null | undefined) {
  if (value == null) return "—";
  return value >= 1000 ? `${(value / 1000).toFixed(2)} с` : `${Math.round(value)} мс`;
}

function num(value: number | null | undefined) {
  return value == null ? "—" : value.toLocaleString("ru-RU");
}

function money(value: number | null | undefined, currency: string | null) {
  if (value == null) return "—";
  return `${value.toFixed(4)} ${currency ?? ""}`.trim();
}

function Bar({ label, value, max }: { label: string; value: number; max: number }) {
  const width = max > 0 ? Math.max(2, Math.round((value / max) * 100)) : 0;
  return (
    <div className="stage-row">
      <span>{label}</span>
      <div className="stage-track"><i style={{ width: `${width}%` }} /></div>
      <b>{ms(value)}</b>
    </div>
  );
}

function StageBreakdown({ stages }: { stages: RequestDetail["stage_ms"] }) {
  const top = Object.entries(stages).filter(([key, value]) => key !== "retrieval_stages_ms" && typeof value === "number") as [string, number][];
  const retrieval = Object.entries(stages.retrieval_stages_ms ?? {}) as [string, number][];
  const topMax = Math.max(0, ...top.map(([, value]) => value));
  const retrievalMax = Math.max(0, ...retrieval.map(([, value]) => value));
  return (
    <div className="detail-grid">
      <div>
        <h3 className="section-title">Этапы запроса</h3>
        {top.map(([key, value]) => <Bar key={key} label={stageLabels[key] ?? key} value={value} max={topMax} />)}
      </div>
      {retrieval.length > 0 && (
        <div>
          <h3 className="section-title">Этапы поиска</h3>
          {retrieval.map(([key, value]) => <Bar key={key} label={retrievalLabels[key] ?? key} value={value} max={retrievalMax} />)}
        </div>
      )}
    </div>
  );
}

function RequestDetailPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const query = useQuery({
    queryKey: ["admin-request", id],
    queryFn: () => api<RequestDetail>(`/api/v1/admin/requests/${id}`),
  });
  if (query.isLoading) return <Loading label="Загружаем запрос" />;
  if (query.error || !query.data) return <ErrorState error={query.error ?? "Нет данных"} retry={() => void query.refetch()} />;
  const item = query.data;
  return (
    <section className="panel form-panel">
      <div className="panel-heading">
        <h2>Запрос от {dateFormat.format(new Date(item.created_at))}</h2>
        <button className="button button-outline button-small" onClick={onClose}>Закрыть</button>
      </div>
      <p><b>Вопрос:</b> {item.question}</p>
      <p className="muted small">
        {item.username} · {item.route ?? "—"} · источник: {sourceLabels[item.source ?? "unknown"] ?? item.source} ·
        модель: {item.llm_model ?? "—"} · кэш: {item.cache_status ?? "—"} · статус: {item.status}
        {item.error_type ? ` · ошибка: ${item.error_type}` : ""}
      </p>
      <p className="muted small">
        Источников найдено: {num(item.source_count)} · процитировано: {num(item.cited_count)} ·
        ссылки: {item.citation_status ?? "—"} · символов в ответе: {num(item.answer_chars)} ·
        токены: {num(item.prompt_tokens)} + {num(item.completion_tokens)} · стоимость: {money(item.cost_estimate, item.cost_currency)}
      </p>
      <StageBreakdown stages={item.stage_ms} />
    </section>
  );
}

export function AdminRequestsPage() {
  const [hours, setHours] = useState(24);
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const [username, setUsername] = useState("");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);

  const summary = useQuery({
    queryKey: ["admin-request-summary", hours],
    queryFn: () => api<Summary>(`/api/v1/admin/requests/summary?hours=${hours}`),
    refetchInterval: 15_000,
  });

  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
  if (source) params.set("source", source);
  if (status) params.set("status", status);
  if (username.trim()) params.set("username", username.trim());

  const list = useQuery({
    queryKey: ["admin-requests", params.toString()],
    queryFn: () => api<ListResponse>(`/api/v1/admin/requests?${params.toString()}`),
    refetchInterval: 15_000,
  });

  const totalPages = Math.max(1, Math.ceil((list.data?.total ?? 0) / PAGE_SIZE));

  return (
    <div className="page">
      <PageTitle
        eyebrow="АДМИНИСТРИРОВАНИЕ"
        title="Запросы ассистента"
        description="Время, токены и источник каждого ответа. Обновляется каждые 15 секунд."
      />

      <div className="filter-toolbar">
        <select value={hours} onChange={(event) => setHours(Number(event.target.value))} aria-label="Период">
          {periods.map((period) => <option key={period.value} value={period.value}>{period.label}</option>)}
        </select>
      </div>

      {summary.isLoading ? <Loading label="Считаем сводку" /> : summary.error || !summary.data ? (
        <ErrorState error={summary.error ?? "Нет данных"} retry={() => void summary.refetch()} />
      ) : (
        <>
          <section className="stats-grid">
            {[
              { label: "Запросов", value: num(summary.data.requests), icon: Activity },
              { label: "Ошибок", value: num(summary.data.errors), icon: RefreshCw },
              { label: "Среднее время", value: ms(summary.data.avg_total_ms), icon: Timer },
              { label: "p95 время", value: ms(summary.data.p95_total_ms), icon: Timer },
              { label: "Среднее LLM", value: ms(summary.data.avg_llm_ms), icon: Timer },
              { label: "Токены вход / выход", value: `${num(summary.data.prompt_tokens)} / ${num(summary.data.completion_tokens)}`, icon: Coins },
              { label: "Оценка стоимости", value: money(summary.data.cost_estimate, summary.data.cost_currency), icon: Coins },
              { label: "Максимум", value: ms(summary.data.max_total_ms), icon: Timer },
            ].map(({ label, value, icon: Icon }) => (
              <article className="stat-card panel" key={label}>
                <div className="stat-icon"><Icon size={18} /></div>
                <span className="muted small">{label}</span>
                <strong className="stat-value">{value}</strong>
              </article>
            ))}
          </section>

          {summary.data.by_source.length > 0 && (
            <div className="table-wrap panel" style={{ marginTop: 16 }}>
              <table className="data-table">
                <thead><tr><th>Источник ответа</th><th>Запросов</th><th>Среднее время</th></tr></thead>
                <tbody>
                  {summary.data.by_source.map((row) => (
                    <tr key={row.source}>
                      <td>{sourceLabels[row.source] ?? row.source}</td>
                      <td>{num(row.count)}</td>
                      <td>{ms(row.avg_total_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      <div className="filter-toolbar" style={{ marginTop: 20 }}>
        <select value={source} onChange={(event) => { setSource(event.target.value); setPage(0); }} aria-label="Источник">
          <option value="">Все источники</option>
          {Object.entries(sourceLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <select value={status} onChange={(event) => { setStatus(event.target.value); setPage(0); }} aria-label="Статус">
          <option value="">Любой статус</option>
          <option value="ok">Успешно</option>
          <option value="error">Ошибка</option>
        </select>
        <input
          value={username}
          onChange={(event) => { setUsername(event.target.value); setPage(0); }}
          placeholder="Имя пользователя"
          aria-label="Пользователь"
        />
      </div>

      {list.isLoading ? <Loading label="Загружаем запросы" /> : list.error || !list.data ? (
        <ErrorState error={list.error ?? "Нет данных"} retry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <EmptyState title="Запросов нет" text="За выбранные условия ни один вопрос не записан." />
      ) : (
        <>
          <div className="table-wrap panel">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Время и вопрос</th><th>Пользователь</th><th>Источник</th><th>Всего</th>
                  <th>LLM</th><th>Токены</th><th>Стоимость</th><th>Статус</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((row) => (
                  <tr
                    key={row.id}
                    className={`request-row ${selected === row.id ? "selected" : ""}`}
                    onClick={() => setSelected(row.id)}
                  >
                    <td>
                      {dateFormat.format(new Date(row.created_at))}
                      <small>{row.question}</small>
                    </td>
                    <td>{row.username}</td>
                    <td>{sourceLabels[row.source ?? "unknown"] ?? row.source}</td>
                    <td>{ms(row.total_ms)}</td>
                    <td>{ms(row.llm_ms)}</td>
                    <td>{num(row.prompt_tokens)} / {num(row.completion_tokens)}</td>
                    <td>{money(row.cost_estimate, row.cost_currency)}</td>
                    <td><span className={`status-pill status-${row.status === "ok" ? "indexed" : "failed"}`}>{row.status === "ok" ? "Успешно" : "Ошибка"}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="pager">
            <button className="button button-outline button-small" disabled={page === 0} onClick={() => setPage(page - 1)}>Назад</button>
            <span className="small muted">Страница {page + 1} из {totalPages} · всего {num(list.data.total)}</span>
            <button className="button button-outline button-small" disabled={page + 1 >= totalPages} onClick={() => setPage(page + 1)}>Дальше</button>
          </div>
        </>
      )}

      {selected && <div style={{ marginTop: 20 }}><RequestDetailPanel id={selected} onClose={() => setSelected(null)} /></div>}
    </div>
  );
}
