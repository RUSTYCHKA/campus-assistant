import { useState } from "react";
import type { FormEvent } from "react";
import { LogIn } from "lucide-react";
import { login } from "../services/api";
import { Brand } from "../components/Logo";

export function LoginPage({ onSuccess }: { onSuccess: () => void }) {
  const [loginName, setLoginName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!loginName.trim() || !password || pending) return;
    setPending(true);
    setError("");
    try {
      await login(loginName.trim(), password);
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось войти");
    } finally {
      setPending(false);
    }
  }

  return <div className="login-page">
    <div className="login-card">
      <div className="brand login-brand" aria-label="Московский Политех"><Brand /></div>
      <div className="eyebrow">ЛИЧНЫЙ КАБИНЕТ</div>
      <h1>Вход в цифровой кампус</h1>
      <p className="muted">Введите логин или email и пароль вашей учётной записи.</p>
      <form className="form-stack" onSubmit={submit}>
        <label>
          Логин или email
          <input
            value={loginName}
            onChange={(event) => setLoginName(event.target.value)}
            autoComplete="username"
            autoFocus
            required
          />
        </label>
        <label>
          Пароль
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        {error && <div className="inline-error" role="alert">{error}</div>}
        <button type="submit" className="button button-primary button-wide" disabled={pending || !loginName.trim() || !password}>
          <LogIn size={18} /> {pending ? "Входим…" : "Войти"}
        </button>
      </form>
      <p className="login-note">
        Доступ выдаёт администратор. Если вы не помните пароль, обратитесь в поддержку университета.
      </p>
    </div>
    <div className="login-art" aria-hidden="true"><img src="/images/robot.png" alt="" /></div>
  </div>;
}
