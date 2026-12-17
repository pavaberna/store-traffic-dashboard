# CI-hibaeset: a kritikus szint határa

A próba a `ci-hiba-bemutato` ágon készült. Ez az ág nincs felhős telepítéshez kötve, és nem került be a `main` ágba.

| | Commit | CI-futás | Eredmény |
|---|---|---|---|
| Hibás változat | `38136be` Kritikus szint határának módosítása | [50117195410](https://github.com/pavaberna/store-traffic-dashboard/actions/runs/50117195410) | sikertelen: 4 teszt elbukott, 59 sikeres |
| Javított változat | `32f9044` Kritikus szint határának javítása | [50119811518](https://github.com/pavaberna/store-traffic-dashboard/actions/runs/50119811518) | sikeres: 63 teszt |

## Tünet

A „Tesztek (pytest)” lépés négy meglévő teszttel bukott el:

```
FAILED tests/test_api_integration.py::test_import_then_occupancy
  assert ['ok', 'warning', 'warning', 'ok'] == ['ok', 'warning', 'critical', 'ok']
FAILED tests/test_api_integration.py::test_occupancy_summary_and_data_range
  assert (10, 'warning', 1) == (10, 'critical', 1)
FAILED tests/test_occupancy.py::test_compute_occupancy_expected_results[A_normal]
FAILED tests/test_occupancy.py::test_compute_occupancy_expected_results[E_ket_kulon_riasztas]
```

Mindegyik ugyanazt mutatja: amikor a létszám pontosan eléri a kapacitást (10 fős boltban 10 fő), a rendszer „kritikus” helyett csak „figyelmeztetés” szintet ad. Emiatt a riasztás is gyengébb szintű lesz.

## Ok

A szándékosan bevitt hiba a szabály besoroló függvényében volt (`backend/domain/occupancy.py`, `classify_level`):

```python
if occupancy > capacity:      # hibás: a kapacitás elérése még nem kritikus
    return "critical"
```

A szabály szerint a kapacitás **elérése** már kritikus, ezért a helyes feltétel `>=`. Ez tipikus határérték-hiba: csak pontosan a határon jelentkezik, ezért a tesztesetek között szándékosan van olyan, amely éppen a kapacitáson áll.

## Javítás

```python
if occupancy >= capacity:
    return "critical"
```

A javítás után a kód megegyezik a `main` ág kódjával. Tesztet nem hagytunk ki és nem módosítottunk.

## Ellenőrzés

- A javított commit CI-futása sikeres: mind a 63 teszt átment.
- A hibát a már meglévő tesztek fogták meg, két szinten: a tiszta szabályfüggvény egységtesztje (`test_occupancy.py`) és a teljes adatutat végigjáró integrációs teszt (`test_api_integration.py`).
