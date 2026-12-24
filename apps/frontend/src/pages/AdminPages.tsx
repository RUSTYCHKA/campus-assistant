import { useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Archive, CalendarPlus, Check, FilePlus2, RefreshCw, Search, Trash2, Upload, Users } from "lucide-react";
import { api, type Role } from "../services/api";
import { EmptyState, ErrorState, Loading, PageTitle } from "../components/States";

type Stats = { users: number; conversations: number; tickets: number; documents: number; indexed_documents: number; failed_documents: number; user_messages: number };
type DocLog = { at: string; level: string; message: string };
type Doc = { id: string; title: string; filename: string; category: string; status: string; error?: string; processing_logs: DocLog[]; created_at: string };
type Group = { id: string; name: string; program: string; year: number };
type AdminUser = { id: string; email: string; username: string; full_name: string; role: Role; is_active: boolean };
type Schedule = { id: string; group_id: string; subject: string; teacher?: string; room?: string; starts_at: string; ends_at: string };
type Deadline = { id: string; group_id: string; subject: string; title: string; description: string; due_at: string; resource_url?: string };
const fmt = (date: string) => new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(date));
const documentStatusLabels: Record<string, string> = {
  uploaded: "В очереди",
  processing: "Индексируется",
  indexed: "Готов",
  failed: "Ошибка",
};
const roles: { value: Role; label: string }[] = [
  { value: "student", label: "Студент" }, { value: "curator", label: "Куратор" }, { value: "admin", label: "Администратор" },
];

export function AdminDashboardPage() {
  const query = useQuery({ queryKey: ["admin-stats"], queryFn: () => api<Stats>("/api/v1/admin/stats") });
  if (query.isLoading) return <Loading label="Загружаем статистику" />;
  if (query.error || !query.data) return <ErrorState error={query.error ?? "Нет данных"} retry={() => void query.refetch()} />;
  const stats = query.data;
  const cards = [
    { label: "Пользователи", value: stats.users, icon: Users },
    { label: "Диалоги", value: stats.conversations, icon: Activity },
    { label: "Обращения", value: stats.tickets, icon: Archive },
    { label: "Документы", value: stats.documents, icon: FilePlus2 },
    { label: "Проиндексировано", value: stats.indexed_documents, icon: Check },
    { label: "Ошибки индексации", value: stats.failed_documents, icon: RefreshCw },
  ];
  return <div className="page">
    <PageTitle eyebrow="АДМИНИСТРИРОВАНИЕ" title="Обзор кампуса" description="Показатели рассчитаны по данным системы." />
    <section className="stats-grid">{cards.map(({ label, value, icon: Icon }) => <article className="stat-card panel" key={label}>
      <div className="stat-icon"><Icon size={19} /></div><div className="stat-value">{value.toLocaleString("ru-RU")}</div><div className="muted small">{label}</div>
    </article>)}</section>
    <section className="panel activity-panel"><div className="eyebrow">ИСПОЛЬЗОВАНИЕ</div><h2>Активность ассистента</h2>
      <div className="activity-number">{stats.user_messages}<span>сообщений студентов сохранено</span></div>
      <p className="muted small">Расширенная аналитика по периодам и метрики Langfuse требуют настройки системы мониторинга.</p>
    </section>
  </div>;
}

export function AdminDocumentsPage() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [notice, setNotice] = useState("");
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["admin-documents", search, statusFilter],
    queryFn: () => api<Doc[]>(`/api/v1/admin/documents?search=${encodeURIComponent(search)}${statusFilter ? `&document_status=${statusFilter}` : ""}`),
    refetchInterval: (query) =>
      query.state.data?.some((document) => document.status === "uploaded" || document.status === "processing")
        ? 2000
        : false,
  });
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      for (const file of files) {
        const form = new FormData();
        form.append("file", file);
        await api("/api/v1/admin/documents", { method: "POST", body: form });
      }
    },
    onSuccess: async () => {
      setSearch("");
      setStatusFilter("");
      setNotice("Файл принят на обработку. Статус обновится после фоновой индексации.");
      await Promise.all([client.invalidateQueries({ queryKey: ["admin-documents"] }), client.invalidateQueries({ queryKey: ["admin-stats"] })]);
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Ошибка загрузки"),
  });
  const reindex = useMutation({
    mutationFn: (id: string) => api(`/api/v1/admin/documents/${id}/reindex`, { method: "POST" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["admin-documents"] }),
    onError: (error) => setNotice(error instanceof Error ? error.message : "Ошибка повторной индексации"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/admin/documents/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      setNotice("Документ и связанные векторные записи удалены.");
      await Promise.all([client.invalidateQueries({ queryKey: ["admin-documents"] }), client.invalidateQueries({ queryKey: ["admin-stats"] })]);
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Не удалось удалить документ"),
  });
  function onFiles(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    if (files.length) upload.mutate(files);
    event.target.value = "";
  }
  return <div className="page">
    <PageTitle eyebrow="БАЗА ЗНАНИЙ" title="Документы" description="Файлы, которые используются для поиска подтверждённых ответов."
      action={<label className="button button-primary upload-button"><Upload size={17} />{upload.isPending ? "Загрузка..." : "Загрузить документы"}
        <input type="file" accept=".pdf,.docx,.txt,.md,.html,.htm" multiple onChange={onFiles} disabled={upload.isPending} /></label>} />
    {notice && <div className="notice-bar">{notice}<button onClick={() => setNotice("")}>×</button></div>}
    <div className="toolbar filter-toolbar"><label className="search-field"><Search size={16} /><input placeholder="Поиск по названию" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
      <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
        <option value="">Все статусы</option><option value="uploaded">Загружен</option><option value="processing">Индексируется</option><option value="indexed">Готов</option><option value="failed">Ошибка</option>
      </select>
    </div>
    {query.isLoading && <Loading label="Загружаем документы" />}
    {query.error && <ErrorState error={query.error} retry={() => void query.refetch()} />}
    {!query.isLoading && !query.error && !query.data?.length && <EmptyState title="Документов пока нет" text="Загрузите PDF, DOCX, TXT, Markdown или HTML, чтобы добавить материалы в базу знаний." />}
    <div className="table-wrap panel"><table className="data-table"><thead><tr><th>Документ</th><th>Категория</th><th>Статус</th><th>Добавлен</th><th>Действия</th></tr></thead>
      <tbody>{query.data?.map((document) => <tr key={document.id}><td><b>{document.title}</b><small>{document.filename}</small>{document.error && <small className="inline-error">{document.error}</small>}
        <details className="document-processing-logs">
          <summary>Логи обработки ({document.processing_logs?.length ?? 0})</summary>
          {document.processing_logs?.length
            ? <div className="document-processing-log-list">{document.processing_logs.map((entry, index) =>
              <div className={`document-processing-log ${entry.level === "error" ? "document-processing-log-error" : ""}`} key={`${entry.at}-${index}`}>
                <time>{fmt(entry.at)}</time><pre>{entry.message}</pre>
              </div>)}</div>
            : <small>Логов пока нет.</small>}
        </details>
      </td>
        <td>{document.category}</td><td><span className={`status-pill status-${document.status}`}>{documentStatusLabels[document.status] ?? document.status}</span></td><td>{fmt(document.created_at)}</td>
        <td className="table-actions"><button className="icon-button" onClick={() => reindex.mutate(document.id)} title="Переиндексировать"><RefreshCw size={16} /></button>
          <button className="icon-button danger-action" onClick={() => {
            if (window.confirm(`Удалить «${document.title}» и его индекс?`)) remove.mutate(document.id);
          }} title="Удалить"><Trash2 size={16} /></button></td></tr>)}</tbody>
    </table></div>
    <p className="data-disclaimer">Сканированные PDF без текстового слоя получают ошибку обработки; OCR в MVP не подключён. Для PDF сохраняется номер страницы каждого фрагмента — переиндексируйте ранее загруженные документы, чтобы обновить источники.</p>
  </div>;
}

export function AdminUsersPage() {
  const [creating, setCreating] = useState(false);
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("student");
  const [groupId, setGroupId] = useState("");
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState("");
  const client = useQueryClient();
  const groups = useQuery({ queryKey: ["admin-groups"], queryFn: () => api<Group[]>("/api/v1/admin/groups") });
  const query = useQuery({
    queryKey: ["admin-users", search],
    queryFn: () => api<AdminUser[]>(`/api/v1/admin/users${search ? `?search=${encodeURIComponent(search)}` : ""}`),
  });
  const create = useMutation({
    mutationFn: () => api("/api/v1/admin/users", { method: "POST", body: JSON.stringify({
      email, username, full_name: name, password, role, group_id: role === "student" && groupId ? groupId : null,
    }) }),
    onSuccess: async () => {
      setCreating(false); setPassword(""); setNotice("Пользователь создан.");
      await Promise.all([client.invalidateQueries({ queryKey: ["admin-users"] }), client.invalidateQueries({ queryKey: ["admin-stats"] })]);
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Не удалось создать пользователя"),
  });
  const update = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) => api(`/api/v1/admin/users/${id}/active?active=${active}`, { method: "PATCH" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["admin-users"] }),
    onError: (error) => setNotice(error instanceof Error ? error.message : "Не удалось обновить пользователя"),
  });
  function submit(event: FormEvent) { event.preventDefault(); setNotice(""); create.mutate(); }
  return <div className="page">
    <PageTitle eyebrow="УЧЁТНЫЕ ЗАПИСИ" title="Пользователи" description="Создание учётных записей и управление доступом."
      action={<button className="button button-primary" onClick={() => setCreating(!creating)}><Users size={17} /> Добавить пользователя</button>} />
    {notice && <div className="notice-bar">{notice}<button onClick={() => setNotice("")}>×</button></div>}
    {creating && <form className="panel form-panel form-grid" onSubmit={submit}>
      <label>ФИО<input value={name} onChange={(event) => setName(event.target.value)} required minLength={2} /></label>
      <label>Email<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
      <label>Логин<input value={username} onChange={(event) => setUsername(event.target.value)} required minLength={3} /></label>
      <label>Временный пароль<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={12} autoComplete="new-password" /></label>
      <label>Роль<select value={role} onChange={(event) => setRole(event.target.value as Role)}>{roles.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
      {role === "student" && <label>Учебная группа<select value={groupId} onChange={(event) => setGroupId(event.target.value)} required>
        <option value="">Выберите группу</option>{groups.data?.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
      </select></label>}
      {groups.error && <div className="inline-error">{groups.error.message}</div>}
      <div className="form-actions"><button type="button" className="button button-outline" onClick={() => setCreating(false)}>Отмена</button>
        <button className="button button-primary" disabled={create.isPending}>{create.isPending ? "Создаём..." : "Создать"}</button></div>
    </form>}
    <div className="toolbar filter-toolbar"><label className="search-field"><Search size={16} /><input placeholder="Поиск по имени или email" value={search} onChange={(event) => setSearch(event.target.value)} /></label></div>
    {query.isLoading && <Loading label="Загружаем пользователей" />}
    {query.error && <ErrorState error={query.error} retry={() => void query.refetch()} />}
    <div className="table-wrap panel"><table className="data-table"><thead><tr><th>Пользователь</th><th>Роль</th><th>Статус</th><th>Действие</th></tr></thead>
      <tbody>{query.data?.map((person) => <tr key={person.id}><td><b>{person.full_name}</b><small>{person.email} · {person.username}</small></td>
        <td>{roles.find((item) => item.value === person.role)?.label ?? person.role}</td>
        <td><span className={`status-pill ${person.is_active ? "status-indexed" : "status-failed"}`}>{person.is_active ? "Активен" : "Заблокирован"}</span></td>
        <td><button className={`button button-small ${person.is_active ? "button-outline" : "button-primary"}`}
          onClick={() => update.mutate({ id: person.id, active: !person.is_active })}>{person.is_active ? "Заблокировать" : "Разблокировать"}</button></td></tr>)}</tbody>
    </table></div>
  </div>;
}

export function AdminAcademicPage() {
  const [kind, setKind] = useState<"schedule" | "deadlines">("schedule");
  const [editing, setEditing] = useState<string>();
  const [notice, setNotice] = useState("");
  const client = useQueryClient();
  const groups = useQuery({ queryKey: ["admin-groups"], queryFn: () => api<Group[]>("/api/v1/admin/groups") });
  const query = useQuery({
    queryKey: ["admin-academic", kind],
    queryFn: () => api<(Schedule | Deadline)[]>(`/api/v1/admin/${kind}`),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/admin/${kind}/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await Promise.all([client.invalidateQueries({ queryKey: ["admin-academic"] }), client.invalidateQueries({ queryKey: ["admin-stats"] })]);
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Не удалось удалить запись"),
  });
  const save = useMutation({
    mutationFn: async (form: FormData) => {
      const id = form.get("id")?.toString();
      const payload = kind === "schedule" ? {
        group_id: form.get("group_id"), subject: form.get("subject"), teacher: form.get("teacher") || null,
        room: form.get("room") || null, starts_at: new Date(String(form.get("starts_at"))).toISOString(),
        ends_at: new Date(String(form.get("ends_at"))).toISOString(),
      } : {
        group_id: form.get("group_id"), subject: form.get("subject"), title: form.get("title"),
        description: form.get("description") || "", due_at: new Date(String(form.get("due_at"))).toISOString(),
        resource_url: form.get("resource_url") || null,
      };
      return api(`/api/v1/admin/${kind}${id ? `/${id}` : ""}`, {
        method: id ? "PUT" : "POST", body: JSON.stringify(payload),
      });
    },
    onSuccess: async () => {
      setEditing(undefined); setNotice("Изменения сохранены.");
      await client.invalidateQueries({ queryKey: ["admin-academic"] });
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Не удалось сохранить данные"),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice("");
    save.mutate(new FormData(event.currentTarget));
  }
  const editingItem = query.data?.find((item) => item.id === editing) as Schedule | Deadline | undefined;
  return <div className="page">
    <PageTitle eyebrow="АКАДЕМИЧЕСКИЕ ДАННЫЕ" title="Расписание и дедлайны" description="Ручное управление записями, доступными студентам." />
    {notice && <div className="notice-bar">{notice}<button onClick={() => setNotice("")}>×</button></div>}
    <div className="toolbar"><div className="segmented">
      <button className={kind === "schedule" ? "selected" : ""} onClick={() => { setKind("schedule"); setEditing(undefined); }}>Занятия</button>
      <button className={kind === "deadlines" ? "selected" : ""} onClick={() => { setKind("deadlines"); setEditing(undefined); }}>Дедлайны</button>
    </div><button className="button button-primary button-small" onClick={() => setEditing("new")}><CalendarPlus size={16} /> Добавить</button></div>
    {editing && <form className="panel form-grid form-panel" onSubmit={submit}>
      {editingItem && <input type="hidden" name="id" value={editingItem.id} />}
      <label>Учебная группа<select name="group_id" defaultValue={editingItem?.group_id ?? ""} required>
        <option value="">Выберите группу</option>{groups.data?.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
      </select></label>
      <label>Дисциплина<input name="subject" defaultValue={editingItem?.subject ?? ""} required /></label>
      {kind === "schedule" ? <>
        <label>Преподаватель<input name="teacher" defaultValue={(editingItem as Schedule | undefined)?.teacher ?? ""} /></label>
        <label>Аудитория<input name="room" defaultValue={(editingItem as Schedule | undefined)?.room ?? ""} /></label>
        <label>Начало<input type="datetime-local" name="starts_at" defaultValue={editingItem ? new Date((editingItem as Schedule).starts_at).toISOString().slice(0, 16) : ""} required /></label>
        <label>Окончание<input type="datetime-local" name="ends_at" defaultValue={editingItem ? new Date((editingItem as Schedule).ends_at).toISOString().slice(0, 16) : ""} required /></label>
      </> : <>
        <label>Задание<input name="title" defaultValue={(editingItem as Deadline | undefined)?.title ?? ""} required /></label>
        <label>Срок сдачи<input type="datetime-local" name="due_at" defaultValue={editingItem ? new Date((editingItem as Deadline).due_at).toISOString().slice(0, 16) : ""} required /></label>
        <label>Ссылка на ресурс<input type="url" name="resource_url" defaultValue={(editingItem as Deadline | undefined)?.resource_url ?? ""} /></label>
        <label className="full-span">Описание<textarea name="description" rows={3} defaultValue={(editingItem as Deadline | undefined)?.description ?? ""} /></label>
      </>}
      {groups.error && <div className="inline-error">{groups.error.message}</div>}
      <div className="form-actions"><button type="button" className="button button-outline" onClick={() => setEditing(undefined)}>Отмена</button>
        <button className="button button-primary" disabled={save.isPending}>{save.isPending ? "Сохраняем..." : "Сохранить"}</button></div>
    </form>}
    {query.isLoading && <Loading label="Загружаем учебные данные" />}
    {query.error && <ErrorState error={query.error} retry={() => void query.refetch()} />}
    {!query.isLoading && !query.error && !query.data?.length && <EmptyState title="Записей пока нет" text="Добавьте занятие или дедлайн, чтобы он появился в расписании студентов." />}
    <div className="academic-admin-list">{query.data?.map((item) => {
      const group = groups.data?.find((value) => value.id === item.group_id)?.name ?? "Группа";
      const label = kind === "schedule" ? `${(item as Schedule).subject} · ${fmt((item as Schedule).starts_at)} · ${(item as Schedule).room ?? "аудитория не указана"}` :
        `${(item as Deadline).title} · ${(item as Deadline).subject} · ${fmt((item as Deadline).due_at)}`;
      return <div className="admin-record panel" key={item.id}><div><b>{label}</b><small>{group}</small></div>
        <button className="button button-small button-outline" onClick={() => setEditing(item.id)}>Изменить</button>
        <button className="icon-button danger-action" onClick={() => {
          if (window.confirm("Удалить запись?")) remove.mutate(item.id);
        }} aria-label="Удалить"><Trash2 size={16} /></button></div>;
    })}</div>
  </div>;
}
