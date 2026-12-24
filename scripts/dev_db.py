import os
import subprocess
import sys
import time
from urllib.error import URLError
import urllib.request
from pathlib import Path

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "apps" / "backend"
ENVIRONMENT = {
    key: value
    for key, value in dotenv_values(ROOT / ".env").items()
    if key and value is not None
}
ENVIRONMENT = {**os.environ, **ENVIRONMENT}


def run(command: list[str], *, cwd: Path = ROOT, quiet: bool = False) -> int:
    result = subprocess.run(
        command, cwd=cwd, env=ENVIRONMENT, check=False, capture_output=True, text=True
    )
    if result.returncode and not quiet:
        if result.stdout:
            print(result.stdout, end="", file=sys.stderr)
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        if not result.stdout and not result.stderr:
            print(f"Команда завершилась с кодом {result.returncode}: {command}", file=sys.stderr)
    return result.returncode


def wait_for_dependencies(timeout: int = 90) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        postgres_ready = run(
            [
                "docker", "compose", "exec", "-T", "postgres",
                "pg_isready", "-U", ENVIRONMENT.get("POSTGRES_USER", "campus"),
                "-d", ENVIRONMENT.get("POSTGRES_DB", "campus"),
            ],
            quiet=True,
        ) == 0
        redis_ready = run(
            ["docker", "compose", "exec", "-T", "redis", "redis-cli", "ping"],
            quiet=True,
        ) == 0
        try:
            with urllib.request.urlopen("http://localhost:6333/healthz", timeout=2):
                qdrant_ready = True
        except (URLError, TimeoutError):
            qdrant_ready = False
        if postgres_ready and redis_ready and qdrant_ready:
            return True
        print("Ожидаю готовности PostgreSQL, Redis и Qdrant...")
        time.sleep(3)
    return False


def main() -> int:
    if run(["docker", "compose", "config", "--quiet"]):
        print("Не удалось проверить Docker Compose и .env.", file=sys.stderr)
        return 1
    if run(["docker", "compose", "up", "-d", "postgres", "redis", "qdrant"]):
        print("Не удалось запустить PostgreSQL, Redis и Qdrant.", file=sys.stderr)
        return 1
    if not wait_for_dependencies():
        print("Сервисы не запустились вовремя. Проверьте Docker Desktop и логи контейнеров.", file=sys.stderr)
        return 1
    if run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND):
        print("Миграции БД завершились ошибкой.", file=sys.stderr)
        return 1
    if run([sys.executable, "-m", "app.seed"], cwd=BACKEND):
        print("Не удалось загрузить демонстрационные данные.", file=sys.stderr)
        return 1
    print("Локальная БД готова. Запускайте backend, frontend и worker.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
