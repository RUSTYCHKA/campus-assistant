import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if shutil.which("docker") is None:
        print("Docker CLI не найден. Установите Docker Desktop и добавьте docker в PATH.", file=sys.stderr)
        return 1

    validate = subprocess.run(
        ["docker", "compose", "config", "--quiet"],
        cwd=PROJECT_ROOT,
        check=False,
    )
    if validate.returncode:
        print("Проверьте docker-compose.yml и локальный .env.", file=sys.stderr)
        return validate.returncode

    print("Запускаю Campus MVP. Для остановки нажмите Stop в PyCharm или Ctrl+C.")
    try:
        return subprocess.run(
            ["docker", "compose", "up", "--build"],
            cwd=PROJECT_ROOT,
            check=False,
        ).returncode
    except KeyboardInterrupt:
        subprocess.run(["docker", "compose", "down"], cwd=PROJECT_ROOT, check=False)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
