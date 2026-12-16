# FootfallWatch – bolti vevőforgalom-figyelő

> Multi paradigmás programozási nyelvek – Python-beadandó, 2026/2027. I. félév

*A dokumentáció a fejlesztéssel párhuzamosan készül.*

## Tartalom

1. [Az alkalmazás](#1-az-alkalmazás)
2. [Használat](#2-használat)
3. [Karbantartás](#3-karbantartás)
4. [Ellenőrzések](#4-ellenőrzések)
5. [Tervezési döntések](#5-tervezési-döntések)
6. [Források, AI-használat, bővítések](#6-források-ai-használat-bővítések)

---

## 1. Az alkalmazás

### Cél

A kiskereskedelmi boltok bejáratainál elhelyezett számlálók belépési és kilépési adatokat termelnek. A FootfallWatch ezek 15 perces összesítéseiből:

- becsüli a boltban tartózkodók számát,
- jelzi, mikor éri el a létszám a figyelmeztetési vagy a kritikus (kapacitás) szintet,
- webes dashboardon jeleníti meg a forgalmat és a telítettséget.

### Komponensek

| Komponens | Technológia | Hol fut |
|---|---|---|
| Backend (REST API) | FastAPI | Render |
| Frontend | Streamlit | Streamlit Community Cloud |
| Adatbázis | PostgreSQL 16, SQLAlchemy ORM | Render |
| Karbantartó vezérlő | Python, asyncio, APScheduler | helyi gép |

*A feldolgozási szabály, az adatforrás, az adatút és a paradigmák leírása a következő verziókban kerül ide.*

---

## 2. Használat

### Követelmények

- Python **3.14**
- Docker (a helyi PostgreSQL-hez)
- PostgreSQL 16 kliens eszközök (`pg_dump`, `pg_restore`), ezeket a karbantartó vezérlő használja

### Telepítés

A projekt gyökérkönyvtárából (Windows PowerShell):

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

A függőségek pontos verziói a `requirements.txt` fájlban vannak rögzítve.

### Beállítások

Minden környezetfüggő beállítás környezeti változóból érkezik:

- **Helyben:** a `.env` fájlból, amely a `.env.example` másolata.
- **A felhőben:** a szolgáltató beállítási felületéről.

A `.env` fájl nem kerül a Git-tárolóba.

### Indítás

```powershell
uvicorn backend.main:app --reload
```

| Cím | Mit mutat |
|---|---|
| http://localhost:8000/health | állapotellenőrzés |
| http://localhost:8000/docs | interaktív API-dokumentáció |

---

## 3. Karbantartás

*Kidolgozás alatt.*

## 4. Ellenőrzések

### Tesztek

```powershell
python -m pytest
```

## 5. Tervezési döntések

*Kidolgozás alatt.*

## 6. Források, AI-használat, bővítések

*Kidolgozás alatt.*
