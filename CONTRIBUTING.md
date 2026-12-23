# Cum contribui

Mulțumesc că vrei să ajuți. Proiectul e mic și întreținut în timpul liber, deci răspunsurile pot dura câteva zile.

Limba proiectului e româna: cod, documentație, issues și pull requests. Dacă nu scrii în română, poți scrie în engleză.

## Înainte de cod

- **Pentru orice modificare mai mare decât o corectură, deschide întâi un issue.** Discutăm ce și de ce înainte să scrii cod.
- **O sursă nouă** începe cu un issue din șablonul **Sursă nouă** și cu auditul descris în [docs/surse.md](docs/surse.md#cum-se-auditează-o-sursă-nouă). Pull request-urile care adaugă o sursă fără audit aprobat se închid.
- **Regulile** (zone, situație, statut, expirare) se schimbă doar după discuție într-un issue cu eticheta `reguli`. Vezi [docs/reguli.md](docs/reguli.md).

## Rularea locală

Ai nevoie de Docker și de Python 3.13.

```sh
cp .env.example .env            # completează DB_PAROLA
docker compose up -d --build    # aplicația, pe http://localhost:8080/
```

## Teste

Testele rulează pe o bază PostgreSQL + PostGIS separată, `roew_test`, pentru că golesc tabelele. Nu le rula pe baza de producție. Ca protecție, testele pornesc doar dacă numele bazei (`DB_NUME`) se termină în `_test`; altfel se opresc înainte să se conecteze. Verificarea privește doar numele, deci nu denumi așa o bază cu date pe care vrei să le păstrezi.

```sh
docker run -d --name roew-test -e POSTGRES_USER=roew -e POSTGRES_PASSWORD=parola-locala \
    -e POSTGRES_DB=roew_test -p 5433:5432 postgis/postgis:17-3.7

python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

DB_HOST=127.0.0.1 DB_PORT=5433 DB_NUME=roew_test DB_PAROLA=parola-locala \
    python -m pytest -c teste/pytest.ini teste
```

La final: `docker rm -f roew-test`.

Aceleași teste rulează automat în GitHub Actions la fiecare pull request. Un pull request se acceptă doar cu testele trecute.

Testele nu apelează sursele reale: răspunsurile sunt simulate cu `httpx.MockTransport`. Datele de test din `teste/date/` sunt sintetice. Nu adăuga răspunsuri reale ale surselor în repo fără să verifici că licența lor permite redistribuirea.

## Stilul codului

- Python 3.13, `async` peste tot unde se lucrează cu rețeaua sau baza de date.
- Numele de variabile, funcții și mesajele din log sunt în română, fără diacritice în identificatori.
- Linii de cel mult 120 de caractere, unde se poate.
- Comentariile explică **de ce**, nu ce face codul.
- SQL scris direct, cu parametri (`%s`), niciodată prin concatenare de text.
- Nicio dependență nouă fără discuție în issue.
- Schema (`db/schema.sql`) se modifică doar aditiv (`IF NOT EXISTS`, coloane noi cu valoare implicită), ca o actualizare să nu piardă date.
- Fiecare comportament nou are un test în `teste/`.

## Pull requests

1. Fă un fork și o ramură din `main`, cu un nume scurt: `fix/expirare-alerte`, `sursa/dimap`.
2. Commit-uri mici, cu mesaje care spun ce și de ce.
3. **Semnează fiecare commit** (vezi DCO mai jos).
4. Completează șablonul pull request-ului.
5. Actualizează `CHANGELOG.md`, secțiunea „Nelansat”, dacă schimbarea e vizibilă pentru utilizatori.

## Developer Certificate of Origin (DCO)

Fiecare commit trebuie să conțină o linie `Signed-off-by`, prin care confirmi că ai dreptul să trimiți codul sub licența proiectului, conform [Developer Certificate of Origin 1.1](https://developercertificate.org/). Git o adaugă automat:

```sh
git commit -s -m "Mesajul commit-ului"
```

Linia arată așa: `Signed-off-by: Nume Prenume <adresa@exemplu.ro>`. Poți folosi adresa `…@users.noreply.github.com`. Un pull request fără semnătură nu trece verificarea automată.

Ai uitat? `git commit --amend -s` pentru ultimul commit, sau `git rebase --signoff main` pentru toate, apoi `git push --force-with-lease`.

## Licență

Contribuind, accepți ca munca ta să fie publicată sub [Apache License 2.0](LICENSE).
