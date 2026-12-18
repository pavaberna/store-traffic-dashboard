# FootfallWatch – bolti vevőforgalom-figyelő

> Multi paradigmás programozási nyelvek – Python-beadandó, 2026/2027. I. félév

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

### Témaspecifikus szabály: telítettség és riasztás

Helye: `backend/domain/occupancy.py`, függvénye: `compute_occupancy(slots, policy) -> OccupancyReport`.

**Bemenet:**

- egy bolt egy üzleti napjának 15 perces sávjai (belépők és kilépők, az összes bejárat összegezve),
- a bolt kapacitása,
- a figyelmeztetési arány (`warn_ratio`).

**Számítás:**

1. A bolt üresen nyit. Minden sávban: `bent = max(0, előző + belépők − kilépők)`.
2. Ha a különbség 0 alá menne, a sáv `inconsistent` jelölést kap (szenzorhiba gyanúja).
3. Szint:
   - `critical`, ha `bent >= kapacitás`,
   - `warning`, ha `bent >= ceil(kapacitás × warn_ratio)`,
   - egyébként `ok`.
4. Az egymást követő `warning`/`critical` sávok egy riasztási időszakká vonódnak össze. Az időszak szintje a benne előforduló legmagasabb szint, a vége az utolsó sáv vége.
5. A hiányzó sávok 0/0-nak számítanak.

**Kimenet:**

- sávonként: létszám, szint, inkonzisztencia,
- a riasztási időszakok,
- a napi csúcs és az időpontja,
- a záráskor bent maradt becsült létszám,
- az inkonzisztens sávok száma.

**Hibás bemenet** (`ValueError`):

- nem pozitív kapacitás vagy `(0, 1]` tartományon kívüli arány,
- negatív szám,
- ismétlődő vagy nem növekvő időpont,
- nem 15 perces rácsra eső vagy időzóna nélküli időpont.

Üres bemenetre üres jelentést ad.

**Korlátok:**

- A becslés feltételezi, hogy a bolt üresen nyit, és minden be- és kilépés számlált bejáraton halad át.
- A szenzorhibát csak a negatívba forduló becslésnél ismeri fel; a „túl kevés kilépést” nem tudja megkülönböztetni a valóban bent maradó vásárlóktól (erre utal a záráskori maradék).
- A felbontás 15 perc, ezért a sávon belüli csúcs nem látszik.

**Tesztesetek** (kapacitás 10, arány 0.8, küszöb 8; sávok 10:00-tól; `tests/fixtures/traffic_cases.py`):

| Eset | Sávok (be, ki) | Létszám | Elvárt eredmény |
|---|---|---|---|
| A – normál | (5,0) (4,1) (3,1) (0,6) | 5, 8, 10, 4 | riasztás 10:15–10:45 critical, csúcs 10, maradék 4 |
| B – határ alatt | (7,0) (0,7) | 7, 0 | nincs riasztás (7 < 8) |
| C – pont a küszöbön | (8,0) (0,8) | 8, 0 | riasztás 10:00–10:15 warning |
| D – szenzorhiba | (2,0) (0,5) (3,0) | 2, 0, 3 | 1 inkonzisztens sáv, nincs riasztás |
| E – két riasztás | (9,0) (0,5) (6,0) | 9, 4, 10 | 10:00–10:15 warning; 10:30–10:45 critical |
| F – üres | – | – | csúcs 0, nincs időpont |
| G – hibás | kapacitás 0, negatív szám, duplikált vagy 10:07-es időpont | – | `ValueError` |

### Adatforrás: szimulált okoskamerák

A boltok bejáratain okoskamerák számolják a belépőket és a kilépőket, és a belépők nemét és korcsoportját is becsülik. A demóban valódi eszközök nincsenek, ezeket egy **determinisztikus szimulátor** helyettesíti (`backend/simulator/`).

A szimulátor ugyanolyan HTTP-felületen ad adatot, mint egy valódi eszköz-gateway:

```
GET /sim/devices/{eszközkód}/counts?from=…&to=…
```

**Módszer** (`generator.generate_day`):

- 15 perces sávok nyitástól zárásig,
- napszak szerinti súlyok (reggeli, ebéd- és délutáni csúcs), szombaton ×1,3, vasárnap ×0,7,
- a vásárlók 15–60 percet töltenek bent, és záráskor mindenki kilép,
- ritkán szándékos szenzorhiba (kilépés-többlet).

A véletlengenerátor kezdőértéke az eszközkódból, a dátumból és a `SIM_SEED` beállításból készül, ezért ugyanarra a napra mindig ugyanaz az adat jön ki.

**Demóboltok** (fiktívek, `backend/simulator/catalog.py`):

| Kód | Kapacitás | Figyelmeztetés | Nyitvatartás | Bejáratok |
|---|---|---|---|---|
| BP-CENTRUM | 60 | 80% | 07–21 | Főbejárat (70%), Oldalbejárat (30%) |
| BP-PLAZA | 120 | 80% | 10–21 | Pláza-bejárat |
| VIDEK-1 | 25 | 75% | 06–20 | Főbejárat |

**Adatvédelem:** a rendszer csak sávonként összesített számokat kezel (pl. „10:00–10:15, nő, 18–29 év: 3 fő”), egyénre visszavezethető adatot nem tárol.

### Adatút

Példa: „Adatok importálása” a felületen.

1. A Streamlit-felület meghívja a `POST /api/imports` végpontot (bolt, dátumtól, dátumig).
2. `api/imports.py` → `TrafficImportService.run_import()`.
3. A szolgáltatás `import_run` rekordot nyit (`running`), majd kameránként meghívja a `CounterClient.fetch()`-et. Ez HTTP-n kéri le a sávokat a kamerarendszertől, 5 másodperces időkorláttal, és átmeneti hibánál legfeljebb 3-szor újrapróbálkozik.
4. A `domain/validation.validate_readings()` tiszta függvény ellenőrzi az adatot (időzóna, 15 perces rács, nem negatív számok, a demográfia összege).
5. A `repositories/traffic.upsert_readings()` idempotensen menti a sávokat: új → beszúrás, azonos → kihagyás, eltérő → frissítés, kézi → nem írja felül.
6. Siker esetén commit és `succeeded` állapot. Hiba esetén rollback, és az import `failed` állapottal, külön tranzakcióban rögzül.
7. Az API `ImportResult` választ ad (új, frissített és kihagyott sávok száma). A felület ezután a `GET /api/stores/{id}/occupancy` végponttal kéri le a telítettséget, amelyet a `TrafficQueryService` számol a `compute_occupancy` szabállyal.

### Rétegek

| Mappa | Felelősség |
|---|---|
| `backend/api/` | HTTP-végpontok |
| `backend/schemas/` | kérés- és válaszmodellek (Pydantic) |
| `backend/services/` | alkalmazási logika |
| `backend/repositories/` | adatbázis-műveletek |
| `backend/db/` | ORM-modellek, kapcsolat |
| `backend/domain/` | tiszta számítások, I/O nélkül |
| `backend/simulator/` | a szimulált kamerarendszer |
| `frontend/` | Streamlit-felület; csak a REST API-n keresztül éri el az adatokat (`ApiClient`) |

### Paradigmák a kódban

| Paradigma | Hol | Miért ez a paradigma |
|---|---|---|
| Funkcionális | `backend/domain/occupancy.py`: `compute_occupancy`, `running_occupancy`, `classify_level`, `alert_windows`, `summarize_day` | tiszta függvények: azonos bemenetre azonos kimenet, nincs I/O, nincs óra, a bemenetet nem módosítják; `frozen` adattípusok, `itertools.accumulate` és `groupby` |
| Funkcionális | `backend/domain/aggregation.py`: `merge_devices`, `fill_missing_slots`, `bucket_totals`; `validation.py`: `validate_readings` | összevonás, hiánypótlás és ellenőrzés mellékhatás nélkül |
| Funkcionális | `backend/domain/fingerprint.py`: `rows_digest`, `report_digest`, `compare_fingerprints`; `maintenance/decision.py`: `decide` | lenyomatszámítás és cseredöntés tiszta függvényként, ezért mesterséges idővel és adattal tesztelhető |
| Objektumorientált | `backend/services/`: `CounterClient`, `TrafficImportService`, `TrafficQueryService`, `AutoImportScheduler` | saját állapot (kapcsolat, munkamenet, ütemező) és érdemi működés; a függőségek a konstruktorban kerülnek be, tesztben cserélhetők |
| Objektumorientált | `backend/api/maintenance_guard.py`: `MaintenanceGuard` | middleware-objektum, amely zárral védve számolja a futó írásokat, és minden kérésnél dönt |
| Objektumorientált | `frontend/api_client.py`: `ApiClient`; `maintenance/render_api.py`: `RenderClient`; `maintenance/state.py`: `RunLock` | a külső rendszerek elérését (cím, időkorlát, újrapróbálás, saját hibatípusok) egy-egy objektum zárja be; a zár környezetkezelő |
| Procedurális | `maintenance/workflow.py`: `STEPS`, `execute`, `step_preflight` … `step_maintenance_off` | a csere rögzített sorrendű lépések sora; minden lépés egy függvény, a futtató sorban hívja őket, és mindegyik után menti az állapotot |
| Procedurális | `backend/db/init_db.py`, `start.py` | séma létrehozása és demóadat-töltés, illetve a helyi indítás egymást követő lépésekből |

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

### Helyi adatbázis

PostgreSQL 16 Dockerben, a gép **5433**-as portján:

```powershell
docker run -d --name footfall-postgres -e POSTGRES_USER=footfall -e POSTGRES_PASSWORD=footfall -e POSTGRES_DB=footfall -p 5433:5432 -v footfall-pgdata:/var/lib/postgresql/data postgres:16-alpine
docker exec footfall-postgres psql -U footfall -c "CREATE DATABASE footfall_test;"
docker exec footfall-postgres psql -U footfall -c "CREATE DATABASE footfall_verify;"
```

Adatbázis-illesztő: `psycopg` 3 (a `requirements.txt` tartalmazza).

### Adatbázis inicializálása

```powershell
python -m backend.db.init_db --seed
```

Létrehozza a sémát (`Base.metadata.create_all`), és betölti a három fiktív demóboltot az eszközeikkel. Többször is futtatható; a már meglévő boltokat kihagyja.

A demóadatok betöltése 2026-07-01-től tegnapig (Q3 és Q4, a generátor közvetlen hívásával; helyben kb. 1–2 perc). Az ismételt futtatás nem duplikál:

```powershell
python -m backend.db.init_db --seed --since 2026-07-01
```

Az utolsó N nap betöltése: `--days N`.

**Adatmodell:**

```
store 1─N device 1─N traffic_record 1─N traffic_demographic
store 1─N import_run 1─N traffic_record
maintenance_probe
```

A `traffic_record` táblában a `(device_id, slot_start)` pár egyedi; erre épül az ismételhető (idempotens) import.

### Beállítások

Minden környezetfüggő beállítás környezeti változóból érkezik:

- **Helyben:** a `.env` fájlból, amely a `.env.example` másolata.
- **A felhőben:** a szolgáltató beállítási felületéről.

A `.env` fájl nem kerül a Git-tárolóba.

### Automatikus import (élő létszám)

`AUTO_IMPORT_ENABLED=true` esetén a backend a háttérben (APScheduler) dolgozik:
- indulás után 15 másodperccel pótolja minden bolt mai napját,
- utána minden negyedóra után 30 másodperccel importálja a nyitva tartó boltok (zárás után még fél óráig) lezárult sávjait.

Ugyanazt az idempotens importot használja, mint a kézi import, így az ismételt futás nem duplikál. Karbantartási módban kimarad, mert akkor tilos írni. A szimulált kamera jövőbeli sávot nem ad, ezért a „Bent most” a valóban lezárult negyedórák alapján számolódik: belépők mínusz kilépők, összegezve a nyitástól.

A dashboard a mai napon élő nézetben van: percenként megnézi, van-e új adat (`st.fragment(run_every=60)`). Az adat negyedórás, ezért a létszám negyedóránként változik; a percenkénti ellenőrzés csak azt biztosítja, hogy az új negyedóra legfeljebb egy perc késéssel megjelenjen. A bolt neve alatt az adat frissessége látszik, például „utolsó frissítés: 17:45 (3 perce)”. A Render ingyenes csomagján a szolgáltatás inaktivitás után elalszik. Amíg valaki nézi a dashboardot, a percenkénti frissítés ébren tartja, ébredéskor pedig a pótló import behozza a kimaradt sávokat.

### Indítás

Egy paranccsal (a venv Pythonjával):

```powershell
python start.py
```

Elindítja a backendet (http://localhost:8000), megvárja, hogy válaszoljon, majd elindítja a felületet (http://localhost:8501), és lefuttat egy karbantartási ellenőrzést (`python -m maintenance check`). Az ellenőrzés csak lekérdez: cserét vagy törlést soha nem indít. Ha a Render beállításai hiányoznak a `.env`-ből, az ellenőrzés hibát ír a naplóba, a többi rész ettől még fut.

**Leállítás:** `Ctrl+C` abban a terminálban, ahol a `start.py` fut. Leállítja a backendet és a felületet is. Ha az egyik folyamat magától leáll, a `start.py` a másikat is leállítja.

Külön is indíthatók, két terminálban:

```powershell
uvicorn backend.main:app --reload
```

| Cím | Mit mutat |
|---|---|
| http://localhost:8000/health | állapotellenőrzés |
| http://localhost:8000/docs | interaktív API-dokumentáció |

A felület egy második terminálban (a backendnek futnia kell):

```powershell
streamlit run frontend/app.py
```

Ez a http://localhost:8501 címen nyílik meg. A backend címét az `API_BASE_URL` adja meg (Streamlit Cloudon a `secrets.toml`-ban), alapértéke `http://localhost:8000`.

### A felület oldalai

| Oldal | Mit mutat |
|---|---|
| Áttekintés (dashboard) | négy kártya a mai napról (ha még nincs mai adat, az utolsó adatnapról): telítettség (bent most, szint, kihasználtság, a nap görbéje), forgalom (belépők az előző hét azonos napjához képest, óránkénti diagram), demográfia, riasztások (a mai riasztások és az utolsó 7 nap csúcsai). Minden kártyán „Részletek” link |
| Telítettség | napra: a becsült létszám 15 perces sávonként, küszöbvonalakkal, riasztási időszakokkal és gyanús sávokkal; hétre, hónapra, negyedévre: napi csúcsok a legrosszabb szint színével és a napok listája |
| Forgalom | belépők óránként (nap), naponként (hét, hónap) vagy hetenként (negyedév); átlagos napszakos profil; részletes lista |
| Demográfia | a belépők nem és korcsoport szerint (csak összesítve) a választott időszakban |
| Adatkezelés | import indítása a kamerákból, korábbi importok, a bolt kapacitásának és figyelmeztetési arányának módosítása |

A részletes oldalakon az időszak lehet nap, hét, hónap vagy negyedév (Q1–Q4). A választóban csak azok az időszakok jelennek meg, amelyekre van adat (`GET /api/stores/{id}/data-range`). A leghosszabb időszak a negyedév; ez belefér a backend 93 napos lekérdezési határába.

Az oldalak között a felső menüsorral lehet váltani, a boltot a fejléc jobb oldalán lehet kiválasztani. Karbantartás alatt a felület figyelmeztetést mutat, és letiltja az írógombokat; a tiltást ettől függetlenül a backend is érvényesíti. A lekérdezések eredményét a felület 60 másodpercig tárolja, adatmódosítás után azonnal frissít.

### API-végpontok

| Metódus és útvonal | Leírás | Siker | Hibák |
|---|---|---|---|
| `GET /api/stores` | boltok a kameráikkal | 200 | – |
| `PATCH /api/stores/{id}` | kapacitás, figyelmeztetési arány, nyitvatartás módosítása | 200 | 404, 422 |
| `POST /api/imports` | kameraadatok importja egy boltra, napokra (max. 31 nap) | 201 | 404, 422, 502 |
| `GET /api/imports?store_id=&limit=` | korábbi importok | 200 | – |
| `GET /api/stores/{id}/occupancy?date=` | telítettség és riasztások egy napra | 200 | 404, 422 |
| `GET /api/stores/{id}/traffic?date_from=&date_to=&granularity=` | óránkénti (`hour`), napi (`day`) vagy heti (`week`) forgalom (max. 93 nap) | 200 | 404, 422 |
| `GET /api/stores/{id}/occupancy-summary?date_from=&date_to=` | napi csúcs, legrosszabb szint, riasztások száma és hossza az időszak minden napjára | 200 | 404, 422 |
| `GET /api/stores/{id}/data-range` | az első és az utolsó nap, amelyre van adat, és az utolsó mentett negyedóra vége (`data_until`) | 200 | 404 |
| `GET /api/stores/{id}/demographics?date_from=&date_to=` | belépők nem és korcsoport szerint | 200 | 404, 422 |

Nem alkalmazási végpontok: `GET /health`, `/docs` (a főcím `/` ide irányít), valamint a szimulátor (`GET /sim/devices/{kód}/counts`).

### Felhős telepítés

| Rész | Cím | Szolgáltatás |
|---|---|---|
| Felület | https://footfallwatch.streamlit.app | Streamlit Community Cloud, `frontend/app.py`, Python 3.14 |
| Backend (API-leírás) | https://footfall-api-jv1r.onrender.com/docs | Render, Free Web Service, Frankfurt, Python 3.14 |
| Adatbázis | csak a backend éri el | Render, Free PostgreSQL 16, Frankfurt |

**Backend (Render Web Service):**
- Build: `pip install -r requirements.txt`
- Start: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
- Health check: `/health`
- Automatikus telepítés a `main` ágról. A `ci-hiba-bemutato` ág nincs telepítve.
- Környezeti változók (a Render „Environment” felületén, a Gitben nincsenek):

| Változó | Érték |
|---|---|
| `PYTHON_VERSION` | `3.14.6` |
| `DATABASE_URL` | a Render-adatbázis belső (Internal) címe – titok |
| `MAINTENANCE_TOKEN` | a Render által generált véletlen érték – titok |
| `AUTO_IMPORT_ENABLED` | `true` |
| `SIMULATOR_BASE_URL` | a szolgáltatás saját címe (a szimulátor ugyanebben a szolgáltatásban fut) |

A Render `postgresql://…` alakú címet ad. A backend ezt a telepített psycopg 3 meghajtóhoz igazítja (`backend/db/session.py`, `normalize_url`).

**Demóadat a felhős adatbázisba:** a saját gépről, a Render-adatbázis külső (External) címével. A cím így nem kerül a parancssori előzmények közé:

```powershell
$env:DATABASE_URL = Read-Host "External Database URL"
python -m backend.db.init_db --seed --since 2026-07-01
Remove-Item Env:DATABASE_URL
```

**Felület (Streamlit Community Cloud):** a Python-verzió és a titkok az app „Advanced settings” felületén vannak. A titkok között egyetlen sor szerepel: `API_BASE_URL = "https://footfall-api-jv1r.onrender.com"`. A felület a mai napot a bolt időzónája szerint számolja, nem a szerver órája szerint, mert a felhős szerverek UTC-ben járnak.

**Üzemeltetési korlátok (ingyenes csomagok):**
- A Render-szolgáltatás kb. 15 perc inaktivitás után elalszik, és az első kérésre kb. egy perc alatt ébred fel. A felület ezt jelzi.
- Alvás alatt az automatikus import sem fut. Ébredéskor a pótló import behozza a kimaradt sávokat.
- Az ingyenes Render-adatbázis 1 GB-os, és **30 nap után lejár**. Ennek kezelése a karbantartó program feladata (3. fejezet).
- A Render ingyenes adatbázisáról nem készül automatikus mentés.

---

## 3. Karbantartás

### Karbantartási mód (írástiltás)

- **Bekapcsolás:** a `MAINTENANCE_MODE=true` környezeti változóval. A Renderen ez a szolgáltatás beállításai között van, ezért az újraindítást és az újratelepítést is túléli.
- **Hatása:** a `MaintenanceGuard` middleware (`backend/api/maintenance_guard.py`) minden `/api` alatti írást (`POST`, `PUT`, `PATCH`, `DELETE`) **503**-mal és `Retry-After` fejléccel utasít el. Az olvasás működik. A middleware számolja a folyamatban lévő írásokat is.
- A tiltást a backend végzi; a felületen letiltott gomb csak kényelmi funkció.

### Belső végpontok

Csak az `X-Maintenance-Token` fejléccel érhetők el (`MAINTENANCE_TOKEN`; az összevetés `secrets.compare_digest`-tel történik). Token nélkül vagy hibás tokennel a válasz **401**.

| Végpont | Leírás |
|---|---|
| `GET /internal/maintenance/status` | karbantartási mód, futó írások és importok, adatbázis-elérhetőség |
| `GET /internal/maintenance/fingerprint?reference_date=` | az adatbázis ujjlenyomata (lásd lent) |
| `POST /internal/maintenance/probe` | próbasor írása és visszaolvasása, karbantartási módban is |

### Ujjlenyomat

A visszaállítás ellenőrzésére szolgál (`backend/domain/fingerprint.py`, `backend/services/fingerprint_service.py`):

- táblánként a sorok száma és a primer kulcs szerint rendezett, kanonikus (időzónától független) tartalom SHA-256 lenyomata,
- az árva rekordok száma kapcsolatonként (elvárt: 0),
- az azonosítóképzés: a sorozatok következő értéke nagyobb-e a tábla legnagyobb `id`-jénél,
- a telítettségi szabály eredményének lenyomata minden boltra, egy rögzített referencianapon.

### Karbantartó vezérlő (`python -m maintenance`)

Külön, a gépen futó program (`maintenance/`). Figyeli a felhős adatbázist, ment és visszaállít, és szükség esetén lecseréli az adatbázist a Render API-n keresztül. A Render ingyenes adatbázisa 30 nap után lejár, és egy munkaterületen egyszerre csak egy lehet belőle, ezért a csere „egypéldányos” úton történik: előbb mentés és helyi próba, aztán a régi törlése, végül az új létrehozása.

| Parancs | Mit csinál |
|---|---|
| `python -m maintenance check` | egy ellenőrzés, csak lekérdez |
| `python -m maintenance run` | ütemező: a beállított időközönként ellenőriz, és ha kell, cserél |
| `python -m maintenance replace` | egy ellenőrzés, és ha a döntés csere, azonnal indítja |
| `python -m maintenance resume` | félbeszakadt csere folytatása az első el nem végzett lépéstől |
| `python -m maintenance backup` | mentés a felhős adatbázisról és próba-visszaállítás a helyi `footfall_verify`-ba |
| `python -m maintenance restore --backup <fájl>` | jóváhagyott visszaállítás egy ellenőrzött mentésből, ha a forrásadatbázis elérhetetlen |
| `python -m maintenance status` | a tartós állapot kiírása |

**Felépítés és paradigmák**

| Modul | Szerep | Paradigma |
|---|---|---|
| `decision.py` | mikor kell és szabad cserélni (tervezett időpont, közeli lejárat, jóváhagyás) | funkcionális: tiszta függvények |
| `render_api.py` | `RenderClient`: aszinkron `httpx` kliens, korlátos újrapróbálás, típusos hibák | objektumorientált |
| `backend_client.py` | `BackendClient`: a belső végpontok hívása tokennel | objektumorientált |
| `backup.py` | `pg_dump` / `pg_restore`, a mentésfájl ellenőrzése | procedurális |
| `verify.py` | ujjlenyomat közvetlen kapcsolaton és összevetés | funkcionális |
| `state.py` | tartós JSON-állapot és zárfájl | objektumorientált |
| `workflow.py` | a csere lépései sorrendben, mindegyik után mentett állapottal | procedurális |
| `__main__.py` | parancssor, `asyncio.run`, APScheduler `AsyncIOScheduler` | procedurális: a parancs alapján sorban hívja a megfelelő műveletet |

**Döntés.** Csere csak akkor indul, ha van ok (elérkezett a `MAINTENANCE_PLANNED_AT` UTC-időpont, vagy a lejáratig kevesebb mint `MAINTENANCE_EXPIRY_WARNING_DAYS` nap van), az adatbázis állapota `available`, és az azonosítója megegyezik a `MAINTENANCE_APPROVED_POSTGRES_ID` előzetes jóváhagyással. Ha a szolgáltató nem érhető el, vagy üres választ ad, nincs csere. Egy teljesített tervezett időpont nem indít újabb cserét.

**A csere lépései** (`workflow.py`, mindegyik után mentett állapot):

1. `preflight`: beállítások, jogosultságok, `pg_dump`/`pg_restore`, mentési könyvtár, jóváhagyások, és az új példány kifejezett terve (free, frankfurt, PostgreSQL 16).
2. `maintenance_on`: `MAINTENANCE_MODE=true` a Render API-n, telepítés, várakozás az élesítésre.
3. `quiesce`: várakozás, amíg nincs futó írás és import.
4. `expected_fingerprint`: a régi adatbázis ujjlenyomata a backenden át; ehhez mér minden későbbi ellenőrzés.
5. `backup`: végső mentés (`pg_dump -Fc`), időbélyeggel és forrásazonosítóval.
6. `verify_local`: visszaállítás a helyi ellenőrző adatbázisba ugyanazzal a függvénnyel, és ujjlenyomat-összevetés.
7. `delete_old`: a régi példány törlése, csak a `MAINTENANCE_DELETE_APPROVED_ID` kifejezett jóváhagyással, majd a törlés megerősítése.
8. `create_new`: új példány; az azonosító azonnal az állapotba kerül.
9. `wait_new`: várakozás, amíg `available`.
10. `restore_new`: visszaállítás az új példányba, ujjlenyomat-összevetés.
11. `switch`: `DATABASE_URL` az új példány belső címére (a többi változó érintetlen), telepítés.
12. `verify_switch`: ujjlenyomat a backenden át, próbaírás, és ellenőrzés, hogy a szokásos írás még 503.
13. `record_success`: az új aktív példány és a teljesített kérés tartós rögzítése.
14. `maintenance_off`: `MAINTENANCE_MODE=false`, telepítés.

**Mentés.** Formátum: `pg_dump` egyedi formátum (`-Fc`). Hely: `maintenance_data/backups/`, név: `<UTC időbélyeg>_<forrás-azonosító>.dump`, mellette egy `.json` metaadat-fájl (forrás, időpont, méret, SHA-256), kapcsolódási adat nélkül. A mappa nem kerül a Gitbe. Visszaállítás előtt a program ellenőrzi, hogy a fájl létezik, nem üres, a lenyomata egyezik, és a `pg_restore` olvasni tudja.

**Visszaállítás elérhetetlen forrásnál (`restore`).** Ha a régi adatbázis már nem elérhető (lejárt vagy törölték), friss mentés nem készülhet. Ilyenkor csak egy meglévő, ellenőrzött mentésből lehet visszaállítani, ehhez a `MAINTENANCE_RESTORE_APPROVED_BACKUP` változóban pontosan annak a mentésfájlnak a nevét kell megadni. A program megtagadja a visszaállítást, ha a forrás `available`, mert egy régebbi mentés felülírná a friss adatot. A naplóba kiírja, mikor készült a mentés, és figyelmeztet, hogy az azóta történt változások hiányozni fognak. A várt ujjlenyomat a mentés helyi visszaállításából készül, a további lépések (új példány, visszaállítás, átállás, ellenőrzés) azonosak a cserével. Mentés nélkül nincs visszaállítás.

**Hibatűrés**

- Egyszerre egy futás: a `maintenance_data/maintenance.lock` zárfájl.
- A `429` és az `5xx` válaszokat, valamint a kapcsolati hibákat korlátozott számban, növekvő várakozással újrapróbálja. A `401`/`403` (jogosultság) és a kvótahiba azonnal megállít, és soha nem vezet magasabb csomagra.
- A létrehozás nem ismételhető kérés. Ha közben szakad meg a kapcsolat, a program a futásazonosítót tartalmazó név és a szolgáltató állapota alapján megkeresi a példányt, és nem hoz létre másodikat.
- Hiba esetén a karbantartási mód bekapcsolva marad, a mentés és az állapot (`maintenance_data/state.json`) megmarad, a napló pedig megmondja, mi változott a felhőben. Folytatás: `python -m maintenance resume`.
- Titok nem kerül naplóba vagy állapotfájlba: a jelszót a `pg_dump` környezeti változóban kapja, a kapcsolódási címek csak memóriában vannak.

**Beállítás.** A `.env.example` „Karbantartó vezérlő” része sorolja fel a változókat. A Render API-kulcsnak a következő jogok kellenek:
- szolgáltatások olvasása;
- környezeti változók olvasása és írása;
- telepítések olvasása és indítása;
- Postgres-példányok olvasása és írása;
- kapcsolódási adatok olvasása.

A környezeti változók írási jogát a `preflight` ellenőrzi; a telepítés indításának jogát nem lehet telepítés nélkül ellenőrizni.

### A felhős csere próbája (2026-12-18)

Tervezett időponttal (`MAINTENANCE_PLANNED_AT=2026-12-18T17:09:00Z`), 5 perces ellenőrzéssel. Útközben két megállás volt, mindkettő után `resume` folytatta:

- **`maintenance_on`, 403:** az API-kulcsnak nem volt joga telepítést indítani. A jog megadása után folytatódott.
- **`quiesce`, időtúllépés:** 8 import „running” állapotban ragadt, mert a Render a futásuk közben állította le a backendet. A program helyesen nem mentett. Javítás: a backend induláskor lezárja a bent maradt futó importokat (`close_interrupted_runs`).

A napló kivonata (azonosítók rövidítve, az azonos várakozási sorok kihagyva):

```
16:58:36Z Ütemező elindult: ellenőrzés 5 percenként
16:58:36Z Ellenőrzés (dpg-…régi): állapot=available, lejárat=2027-01-16T18:14:19Z -> nincs teendő
17:13:36Z Ellenőrzés (dpg-…régi): állapot=available, lejárat=2027-01-16T18:14:19Z -> CSERE: tervezett karbantartás (2026-12-18T17:09:00+00:00)
17:13:38Z Előellenőrzés rendben. Régi: dpg-…régi (free, frankfurt, PostgreSQL 16). Új terv: free, frankfurt, PostgreSQL 16, név: footfall-db-20261218-171336
17:13:38Z ERROR A karbantartás megállt a(z) maintenance_on lépésnél: Render API: hiányzó jogosultság (403)
17:30:38Z Folytatás: 20261218-171336, kész lépések: preflight
17:35:39Z Telepítés élő, karbantartási mód: be
17:35:39Z Írások: 0, futó importok: 8
17:40:43Z ERROR A karbantartás megállt a(z) quiesce lépésnél: Időtúllépés: a futó írások befejeződése (300 mp)
17:51:14Z Folytatás: 20261218-171336, kész lépések: preflight, maintenance_on
17:51:14Z Írások: 0, futó importok: 0
17:51:23Z Várt ujjlenyomat rögzítve (maintenance_probe=0, store=3, device=4, import_run=94, traffic_record=36216, traffic_demographic=170069)
17:51:28Z Mentés kész: 20261218T175124Z_dpg-…régi.dump (1236646 bájt)
17:51:31Z Helyi próba-visszaállítás: egyezik (… traffic_record=36216, traffic_demographic=170069)
17:51:32Z A régi adatbázis törlése megerősítve: dpg-…régi
17:51:35Z Új adatbázis létrehozva: dpg-…új (footfall-db-20261218-171336)
17:52:19Z Új adatbázis állapota: available
17:52:32Z Új példány: egyezik (… traffic_record=36216, traffic_demographic=170069)
17:52:33Z DATABASE_URL átállítva az új példányra: dpg-…új
17:54:07Z Telepítés élő, karbantartási mód: be
17:54:18Z Backend az új példányon: egyezik (… traffic_record=36216, traffic_demographic=170069)
17:54:18Z Próbaírás rendben: 20261218-171336
17:54:18Z A szokásos írások továbbra is tiltva (503)
17:54:18Z Sikeres csere rögzítve: dpg-…régi -> dpg-…új
17:55:43Z Telepítés élő, karbantartási mód: ki
17:55:43Z Karbantartás sikeresen befejeződött: 20261218-171336
```

A csere tényleges ideje (a mentéstől a karbantartás kikapcsolásáig) kb. 4,5 perc volt.

## 4. Ellenőrzések

### Tesztek

```powershell
python -m pytest
```

Az adatbázisos tesztekhez külön tesztadatbázis kell (`TEST_DATABASE_URL` a `.env`-ben, a helyi Docker-Postgres `footfall_test` adatbázisa). A tesztkörnyezet leáll, ha ez megegyezik a `DATABASE_URL`-lel. A séma a tesztfutás elején létrejön, a végén törlődik, és minden teszt üres táblákkal indul.

| Fájl | Típus | Tartalom |
|---|---|---|
| `test_occupancy.py` | egység, paraméterezett | a szabály A–F esetei, a G hibás bemenetek, a függvény tisztasága |
| `test_domain_helpers.py` | egység | összevonás, kiegészítés, időzóna-átváltás, heti bontás (hétfőtől, óraátállítás hetében is) |
| `test_simulator.py` | egység + API, paraméterezett | determinizmus, nyitvatartás, a demográfia összege, hibás kérések, jövőbeli sáv nincs |
| `test_counter_client.py` | egység, paraméterezett | újrapróbálkozás 5xx-nél, nincs újrapróbálkozás 4xx-nél, végső hiba |
| `test_api_integration.py` | integráció | `TestClient` → valódi API és SQLAlchemy-kód → tesztadatbázis. Csak a kamerarendszer helyettesített (`httpx.MockTransport`). Ellenőrzi: import → sorok az adatbázisban → az ismételt import nem duplikál → a telítettség megegyezik a kézzel számolttal; a kapacitás módosítása; kamerahiba → 502 és `failed` import; 404; napi összefoglaló, adattartomány és heti bontás |
| `test_auto_import.py` | egység + integráció, paraméterezett | nyitvatartás (zárás utáni fél óra is), a mai import bekerül és nem duplikál, zárt boltra nincs import, karbantartás alatt kimarad, induláskor a megszakadt importok lezárulnak |
| `test_maintenance_controller.py` | egység, helyettesített Render API (`httpx.MockTransport`) | átmeneti szolgáltatói hiba újrapróbálása, korlátos próbálkozás, jogosultsági és kvótahiba azonnal megáll, kapcsolati hiba nem indít cserét, döntési szabályok, hiányzó, sérült és olvashatatlan mentés, jelszó nem a parancssorban, megszakadt létrehozás után nincs második példány, a hibaüzenet a felhő valós állapotát írja, visszaállítás mentésből csak jóváhagyással, létező mentéssel és elérhetetlen forrásnál, zár és állapot |

### Folyamatos integráció (GitHub Actions)

A `.github/workflows/ci.yml` minden `push`-ra és pull requestre lefut, Ubuntu-gépen, Python 3.14-gyel:

1. eldobható PostgreSQL 16 szolgáltatás a teszteknek (`footfall_test`; a hozzáférése csak a futás idejére él, nem titok),
2. a rögzített függőségek telepítése: `pip install -r requirements.txt`,
3. kódstílus-ellenőrzés: `ruff check .`,
4. a teljes tesztcsomag: `python -m pytest -v`, ugyanaz a parancs, mint helyben.

A `main` ág futásai: [Actions](https://github.com/pavaberna/store-traffic-dashboard/actions?query=branch%3Amain).

### Dokumentált hibaeset

Egy felhős telepítéshez nem kötött ágon (`ci-hiba-bemutato`) szándékos hibát vittünk a szabályba: a `classify_level` függvényben `>=` helyett `>` került, így a kapacitás elérése már nem számított kritikusnak.

| | CI-futás | Eredmény |
|---|---|---|
| Hibás változat | [50117195410](https://github.com/pavaberna/store-traffic-dashboard/actions/runs/50117195410) | sikertelen: 4 meglévő teszt elbukott |
| Javított változat | [50119811518](https://github.com/pavaberna/store-traffic-dashboard/actions/runs/50119811518) | sikeres: mind a 63 teszt átment |

- **Tünet:** 10 fős kapacitásnál 10 főre a tesztek „kritikus” szintet vártak, de „figyelmeztetés” jött.
- **Ok:** határérték-hiba a besorolásban (`>` a helyes `>=` helyett).
- **Javítás:** a feltétel visszaállítása `>=`-re. Tesztet nem hagytunk ki és nem módosítottunk.
- **Ellenőrzés:** a javított commit futása zöld. A hibát a szabály egységtesztje és az integrációs teszt is jelezte.

Részletesen: [`docs/ci_failure_case.md`](docs/ci_failure_case.md).

## 5. Tervezési döntések

### A kamera külön HTTP-szolgáltatásként szimulált

- **Probléma:** valódi okoskamera nincs, de az importnak úgy kell viselkednie, mintha külső rendszerből jönne az adat.
- **Lehetőségek:** (a) a demóadatot közvetlenül az adatbázisba generáljuk; (b) CSV-fájlokat olvasunk be; (c) a szimulátor külön HTTP-végponton ad adatot, az import ezt hívja.
- **Választás:** (c), a `/sim/devices/{code}/counts` végpont és a `CounterClient`.
- **Indok:** így az import a valódi helyzetet gyakorolja: hálózati hiba, időkorlát, újrapróbálás, hibás adat ellenőrzése. A szimulátor egy valódi kamerára vagy kasszarendszerre cserélhető anélkül, hogy az import változna.
- **Korlát:** a szimulátor ugyanabban a szolgáltatásban fut, mint a backend, ezért a backend önmagát hívja. Ha a backend leáll, a „kamera” is leáll vele.

### A visszaállítás ellenőrzése ujjlenyomattal, nem sorszámmal

- **Probléma:** igazolni kell, hogy a mentésből visszaállított adatbázis tartalma azonos az eredetivel.
- **Lehetőségek:** (a) táblánkénti sorszám; (b) néhány kiválasztott lekérdezés összevetése; (c) teljes ujjlenyomat.
- **Választás:** (c). Táblánként a sorszám és a kanonikus tartalom SHA-256 lenyomata, az árva rekordok, a sorozatok állapota és a telítettségi szabály eredménye minden boltra.
- **Indok:** a sorszám nem veszi észre a megváltozott értéket, a kiválasztott lekérdezések pedig csak egy részt fednek le. Az ujjlenyomat ugyanazzal a kóddal készül helyben, közvetlen kapcsolaton és a backenden át is, így egyetlen összevetés mindhárom helyzetet igazolja.
- **Korlát:** a teljes táblákat be kell olvasni, ami nagy adatbázisnál lassú. A mostani mérettel (kb. 200 ezer sor) néhány másodperc.

### Egypéldányos adatbázis-csere

- **Probléma:** a Render ingyenes adatbázisa 30 nap után lejár, és egy munkaterületen egyszerre csak egy lehet belőle.
- **Lehetőségek:** (a) fizetős csomag, amely nem jár le; (b) új példány a régi mellett, majd átállás; (c) mentés, a régi törlése, új példány, visszaállítás.
- **Választás:** (c).
- **Indok:** (a) költséggel jár, és a feladat kizárja az automatikus fizetős váltást; (b) az ingyenes korlát miatt nem lehetséges. A (c) kockázatát az csökkenti, hogy a régi példány csak akkor törlődik, ha a mentést már sikerült helyben visszaállítani és ellenőrizni, és a törléshez külön jóváhagyás kell.
- **Korlát:** a törlés és az új példány elkészülte között nincs élő adatbázis. Ha ekkor akad el a folyamat, csak a helyi mentés marad; ezt a `resume`, végső esetben a `restore` parancs kezeli. Közben a karbantartási mód miatt írás nem történik, így adat nem vész el.

## 6. Források, AI-használat, bővítések

### AI-használat

- **Eszköz:** Claude Code (Anthropic).
- **Mire:** kódírás, magyarázatok és a dokumentáció megfogalmazása.
- **Ellenőrzés:** tesztek, `ruff`, CI, a felület kézi kipróbálása és a karbantartó program felhős próbája.
- **Titkok:** jelszó, API-kulcs és adatbázis-cím nem került az AI-eszközhöz.

### Források

- A használt könyvtárak dokumentációja: FastAPI, Pydantic, SQLAlchemy 2, Streamlit, Altair, APScheduler, httpx, pytest.
- Render API-referencia (adatbázis létrehozása, törlése, kapcsolódási adatok, környezeti változók, telepítés) és a PostgreSQL `pg_dump` / `pg_restore` leírása.
- Az adatok a saját szimulátorból származnak (`backend/simulator/`, rögzített seed), valós személyes adat nincs.
- Átvett minták: rétegzett felépítés (API, szolgáltatás, repository, domain), middleware az írástiltáshoz, függőség-befecskendezés a tesztelhetőséghez, idempotens upsert az importhoz.

### Bővítések

- élő létszám-nézet automatikus negyedórás importtal;
- demográfiai bontás (nem és korcsoport);
- időszakválasztó (nap, hét, hónap, negyedév) a részletes oldalakon.
