"""Helyi indítás egy paranccsal: backend, felület és egy karbantartási ellenőrzés."""

import subprocess
import sys
import time

import httpx

BACKEND_URL = "http://localhost:8000"
FRONTEND_URL = "http://localhost:8501"
HEALTH_TIMEOUT_SECONDS = 60


def start_backend() -> subprocess.Popen:
    """A FastAPI backend indítása uvicornnal."""
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--port", "8000"]
    )


def wait_for_backend() -> bool:
    """Várakozás, amíg a backend /health végpontja válaszol."""
    deadline = time.monotonic() + HEALTH_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{BACKEND_URL}/health", timeout=2).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def start_frontend() -> subprocess.Popen:
    """A Streamlit felület indítása."""
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "frontend/app.py",
            "--server.port",
            "8501",
            "--server.headless",
            "true",
        ]
    )


def run_maintenance_check() -> None:
    """Egyetlen karbantartási ellenőrzés; csak lekérdez, cserét és törlést soha nem indít."""
    subprocess.run([sys.executable, "-m", "maintenance", "check"], check=False)


def stop(processes: list[subprocess.Popen]) -> None:
    """Az elindított folyamatok leállítása."""
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def main() -> int:
    """Indítás sorrendben, majd várakozás Ctrl+C-ig vagy amíg valamelyik folyamat leáll."""
    processes: list[subprocess.Popen] = []
    try:
        processes.append(start_backend())
        if not wait_for_backend():
            print(f"A backend {HEALTH_TIMEOUT_SECONDS} mp alatt sem indult el, leállítás.")
            return 1
        print(f"Backend: {BACKEND_URL}/docs")
        processes.append(start_frontend())
        print(f"Felület: {FRONTEND_URL}")
        run_maintenance_check()
        print("Fut. Leállítás: Ctrl+C")
        while all(process.poll() is None for process in processes):
            time.sleep(1)
        print("Az egyik folyamat leállt, a többit is leállítom.")
        return 1
    except KeyboardInterrupt:
        print("Leállítás...")
        return 0
    finally:
        stop(processes)


if __name__ == "__main__":
    sys.exit(main())
