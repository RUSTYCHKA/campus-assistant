import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { BookOpen, CalendarDays, CircleHelp, LogOut, Menu, X } from "lucide-react";
import type { User } from "../services/api";
import { Brand } from "../components/Logo";

export const CAMPUS_URL = "https://mpunav.ru/";

type NavItem = { to: string; label: string; end?: boolean; external?: boolean };

const publicLinks: NavItem[] = [
  { to: "/", label: "Главная", end: true },
  { to: "/chat", label: "Ассистент" },
  { to: CAMPUS_URL, label: "Кампус", external: true },
  { to: "/documents", label: "Документы" },
  { to: "/contacts", label: "Контакты" },
];

// У администратора только панель управления.
const adminLinks: NavItem[] = [
  { to: "/admin", label: "Обзор", end: true },
  { to: "/admin/documents", label: "База знаний" },
  { to: "/admin/requests", label: "Запросы" },
  { to: "/admin/users", label: "Пользователи" },
  { to: "/admin/academic", label: "Учебные данные" },
  { to: "/tickets", label: "Обращения" },
];

export function Shell({ user, onLogout }: { user?: User; onLogout: () => void }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const location = useLocation();
  const isAdmin = user?.role === "admin";

  // Ассистент доступен только студентам; остальным роль не показывает ссылку.
  const links = isAdmin ? adminLinks : publicLinks.filter((link) => link.to !== "/chat" || !user || user.role === "student");

  useEffect(() => { setMobileOpen(false); setMenuOpen(false); }, [location.pathname]);
  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setMenuOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", onKey); };
  }, [menuOpen]);

  const accountLinks = user && !isAdmin ? [
    ...(user.role === "student" ? [
      { to: "/schedule", label: "Расписание", icon: CalendarDays },
      { to: "/deadlines", label: "Дедлайны", icon: BookOpen },
    ] : []),
    { to: "/tickets", label: "Обращения", icon: CircleHelp },
  ] : [];

  return (
    <div className="site">
      <header className="topbar">
        <button className="mobile-menu icon-button" onClick={() => setMobileOpen(!mobileOpen)}
          aria-label={mobileOpen ? "Закрыть меню" : "Открыть меню"} aria-expanded={mobileOpen}>
          {mobileOpen ? <X size={22} /> : <Menu size={22} />}
        </button>
        <Link to={isAdmin ? "/admin" : "/"} className="brand" aria-label="Московский Политех"><Brand /></Link>
        <nav className={`top-links ${mobileOpen ? "open" : ""}`} aria-label={isAdmin ? "Панель управления" : "Основная навигация"}>
          {links.map(({ to, label, end, external }) => external
            ? <a key={to} href={to} target="_blank" rel="noopener noreferrer">{label}</a>
            : <NavLink key={to} to={to} end={end}>{label}</NavLink>)}
        </nav>
        {user && (
          <div className="profile-menu-wrap" ref={menuRef}>
            <button className="profile-trigger" onClick={() => setMenuOpen(!menuOpen)} aria-expanded={menuOpen} aria-haspopup="menu">
              <span className="avatar">{user.full_name.slice(0, 1)}</span>
              <span className="profile-name">{user.full_name}</span>
            </button>
            {menuOpen && <div className="profile-dropdown" role="menu">
              <span className="muted small dropdown-email">{user.email}</span>
              {accountLinks.map(({ to, label, icon: Icon }) =>
                <Link key={to} to={to} role="menuitem"><Icon size={16} /> {label}</Link>)}
              <button type="button" role="menuitem" className="logout-button" onClick={onLogout}><LogOut size={16} /> Выйти</button>
            </div>}
          </div>
        )}
      </header>
      <main className="site-main"><Outlet /></main>
    </div>
  );
}
