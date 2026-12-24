import { useEffect, useState } from "react";
import type { ReactElement } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, hasSession, logout, UNAUTHORIZED_EVENT, type Role, type User } from "../services/api";
import { Shell } from "./Shell";
import { ErrorState } from "../components/States";
import { LoginPage } from "../pages/LoginPage";
import { HomePage } from "../pages/HomePage";
import { ChatPage } from "../pages/ChatPage";
import { DocumentsPage } from "../pages/DocumentsPage";
import { ContactsPage } from "../pages/ContactsPage";
import { SchedulePage, DeadlinesPage } from "../pages/AcademicPages";
import { TicketsPage, TicketDetailPage } from "../pages/TicketsPage";
import { AdminDashboardPage, AdminDocumentsPage, AdminUsersPage, AdminAcademicPage } from "../pages/AdminPages";
import { AdminRequestsPage } from "../pages/AdminRequestsPage";

/** Закрытые разделы доступны только нужным ролям. */
function Guard({ user, roles, children }: { user: User; roles?: Role[]; children: ReactElement }) {
  if (roles && !roles.includes(user.role)) return <Navigate to={user.role === "admin" ? "/admin" : "/"} replace />;
  return children;
}

/** Публичные страницы не нужны администратору: у него только панель управления. */
function PublicOnly({ user, children }: { user: User; children: ReactElement }) {
  return user.role === "admin" ? <Navigate to="/admin" replace /> : children;
}

function AppRoutes({ onLogout }: { onLogout: () => void }) {
  const query = useQuery({
    queryKey: ["me"],
    queryFn: () => api<User>("/api/v1/me"),
    retry: false,
  });

  if (query.isLoading) return <div className="full-loading" aria-label="Загрузка профиля"><span className="spinner" /></div>;
  if (query.isError || !query.data) {
    return <div className="page"><ErrorState error={query.error} retry={() => void query.refetch()} /></div>;
  }
  const user = query.data;

  return (
    <Routes>
      <Route path="login" element={<Navigate to={user.role === "admin" ? "/admin" : "/"} replace />} />
      <Route element={<Shell user={user} onLogout={onLogout} />}>
        <Route index element={<PublicOnly user={user}><HomePage user={user} /></PublicOnly>} />
        <Route path="campus" element={<Navigate to="/" replace />} />
        <Route path="documents" element={<PublicOnly user={user}><DocumentsPage /></PublicOnly>} />
        <Route path="contacts" element={<PublicOnly user={user}><ContactsPage /></PublicOnly>} />
        <Route path="chat" element={<Guard user={user} roles={["student"]}><ChatPage /></Guard>} />
        <Route path="schedule" element={<Guard user={user} roles={["student"]}><SchedulePage /></Guard>} />
        <Route path="deadlines" element={<Guard user={user} roles={["student"]}><DeadlinesPage /></Guard>} />
        <Route path="tickets" element={<Guard user={user}><TicketsPage user={user} /></Guard>} />
        <Route path="tickets/:ticketId" element={<Guard user={user}><TicketDetailPage user={user} /></Guard>} />
        <Route path="admin" element={<Guard user={user} roles={["admin"]}><AdminDashboardPage /></Guard>} />
        <Route path="admin/documents" element={<Guard user={user} roles={["admin"]}><AdminDocumentsPage /></Guard>} />
        <Route path="admin/users" element={<Guard user={user} roles={["admin"]}><AdminUsersPage /></Guard>} />
        <Route path="admin/academic" element={<Guard user={user} roles={["admin"]}><AdminAcademicPage /></Guard>} />
        <Route path="admin/requests" element={<Guard user={user} roles={["admin"]}><AdminRequestsPage /></Guard>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  const [authenticated, setAuthenticated] = useState(hasSession());
  const queryClient = useQueryClient();

  useEffect(() => {
    const onUnauthorized = () => {
      queryClient.clear();
      setAuthenticated(false);
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [queryClient]);

  function handleLoggedIn() {
    queryClient.clear();
    setAuthenticated(true);
  }

  function handleLogout() {
    void logout();
    queryClient.clear();
    setAuthenticated(false);
  }

  if (!authenticated) return <LoginPage onSuccess={handleLoggedIn} />;
  return <AppRoutes onLogout={handleLogout} />;
}
