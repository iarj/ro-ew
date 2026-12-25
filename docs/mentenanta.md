# Ghidul mentenantului

Pași concreți pentru treburile care se repetă. Pe scurt: totul intră pe `main` prin pull request, testele trebuie să treacă, iar fiecare versiune are un tag și o intrare în CHANGELOG.

## Cum funcționează repo-ul

| Element | Rol |
|---|---|
| Ramura `main` | protejată: nu primește push direct; doar pull requests cu testele trecute |
| Pull request (PR) | propunerea unei schimbări; aici se discută, se testează și se aprobă |
| GitHub Actions | rulează automat testele (`teste.yml`), semnăturile DCO (`dco.yml`) și release-ul (`release.yml`) |
| CODEOWNERS | te cere automat ca reviewer la fiecare PR |
| Dependabot | deschide PR-uri când apar versiuni noi ale dependențelor |
| Etichete și milestone | ordonează issues: ce fel de lucru e și în ce versiune intră |

## Cum accept un pull request

1. **Citește descrierea și issue-ul legat.** Dacă nu există issue pentru o schimbare mare, cere întâi discuția acolo.
2. **Verifică automatizările** de jos din PR: „Teste” și „DCO” trebuie să fie verzi. Dacă un test pică, cere corectura; nu repara tu în locul autorului decât dacă îți cere.
3. **Citește diff-ul** în tab-ul **Files changed**. Întrebări de pus:
   - Face ce spune? Are teste pentru comportamentul nou?
   - Schimbă regulile? Atunci trebuia discutat într-un issue `reguli`.
   - Adaugă o sursă? Atunci auditul trebuie aprobat în issue.
   - Adaugă dependențe, fișiere mari sau date reale ale surselor?
   - Conține parole, tokenuri, adrese IP?
4. **Lasă review-ul:** **Review changes** → **Comment** (întrebări), **Request changes** (trebuie modificat) sau **Approve**. Comentariile pe o linie anume se pun din **Files changed**, cu „+” lângă linie.
5. **Merge:** butonul **Squash and merge**. Toate commit-urile PR-ului devin unul singur pe `main`, iar istoricul rămâne curat. Corectează titlul commit-ului dacă e nevoie și păstrează `(#număr)` la final.
6. Dacă schimbarea e vizibilă pentru utilizatori și autorul nu a completat CHANGELOG-ul, adaug-o tu în „Nelansat”, în același PR sau imediat după.

Pentru propriile tale schimbări: creezi o ramură, faci commit-uri semnate (`git commit -s`), deschizi PR și dai merge după ce testele trec. Nu-ți poți aproba propriul PR; regula ramurii cere 0 aprobări cât lucrezi singur.

### PR-urile Dependabot

- Citește notele de versiune din PR (le include Dependabot).
- Verificarea `semnaturi` rulează și aici: acceptă semnătura proprie a Dependabot, dar numai în PR-urile deschise de el. Un commit adăugat de altcineva în același PR trebuie semnat normal.
- Dacă o verificare obligatorie lipsește sau a rămas blocată, comentează `@dependabot rebase` în PR (sau `@dependabot recreate`, dacă ramura e deja la zi cu `main`): Dependabot reface ramura, iar verificările pornesc din nou.
- Versiunile patch și minor ale bibliotecilor Python vin grupate într-un singur PR; cu testele verzi, se pot accepta.
- **Imaginea `python` din `Dockerfile`** e fixată prin amprentă (`@sha256:…`). Când se schimbă doar amprenta, e aceeași versiune de Python, reconstruită cu actualizări de securitate: cu verificările verzi, se acceptă. Imaginea publicată se schimbă abia la următorul release; dacă actualizarea repară o problemă gravă, fă un release PATCH.
- La o versiune majoră, sau când se schimbă versiunea de Python (3.13 → 3.14), citește ce s-a schimbat și pornește aplicația local înainte de merge.
- PostgreSQL major (17 → 18) e ignorat intenționat: cere migrarea datelor și se planifică separat.

## Cum fac un release

Versiunile urmează [SemVer](https://semver.org/): `MAJOR.MINOR.PATCH`. Cât timp suntem la `0.x`:

- **PATCH** (0.3.1): corecturi, fără schimbări de comportament intenționate;
- **MINOR** (0.4.0): funcții noi, surse noi, schimbări de reguli sau de API.

Pași:

1. Deschide un PR „Versiunea X.Y.Z” care:
   - schimbă `VERSIUNE` în `app/config.py`, versiunea imaginii în `compose.imagine.yaml`, linia „Stare” și comanda `gh attestation verify` din `README.md`;
   - mută conținutul din `## [Nelansat]` într-o secțiune nouă `## [X.Y.Z] - AAAA-LL-ZZ` în `CHANGELOG.md` și actualizează linkurile de la final.
2. Merge, după ce testele trec.
3. Pe GitHub: **Releases** → **Draft a new release** → **Choose a tag** → scrii `vX.Y.Z` → **Create new tag**, ținta (**Target**) `main`. Titlul: `ro-ew X.Y.Z`. La descriere, apasă **Generate release notes** sau copiază secțiunea din CHANGELOG. **Publish release**.
4. Workflow-ul `release.yml` pornește la tag: verifică că versiunea din cod și CHANGELOG corespund tag-ului, apoi atașează `ro-ew-X.Y.Z.tar.gz` și `SHA256SUMS`. Al doilea job, `imagine`, publică `ghcr.io/iarj/ro-ew` cu etichetele `X.Y.Z`, `X.Y` și `latest` și o atestare de proveniență. Dacă pică doar el, release-ul rămâne bun: reia jobul cu **Re-run failed jobs**. Urmărește-l în tab-ul **Actions**. Dacă pică (de exemplu versiunea nu corespunde), șterge release-ul și tag-ul, corectează printr-un PR și reia.
5. **Doar la prima imagine a unui pachet nou:** publicarea poate pica cu `denied`, deși autentificarea și straturile au trecut. GitHub a creat pachetul, dar workflow-ul nu are drept de scriere pe el. Așa a fost la 0.4.0:
   - deschide pachetul (profilul tău → **Packages**), apoi **Package settings**;
   - la **Manage Actions access**, apasă **Add repository**, alege repo-ul și pune **Role** pe **Write**;
   - reia jobul `imagine` cu **Re-run failed jobs**;
   - la **Danger Zone** → **Change visibility**, verifică să fie **Public**. Un pachet făcut public nu mai poate deveni privat.
6. Închide milestone-ul versiunii (**Issues** → **Milestones** → **Close**) și creează-l pe următorul.

Un tag publicat nu se mută. Dacă ai greșit ceva după publicare, faci o versiune nouă (X.Y.Z+1).

## Cum actualizez limitele județelor

Rar, când ANCPI publică o versiune nouă a localităților:

1. Pornește baza de test din [CONTRIBUTING.md](../CONTRIBUTING.md#teste) și rulează `python unelte/judete.py` cu aceleași variabile `DB_…`. Durează 1–2 minute și rescrie `app/date/judete.geojson`.
2. Rulează testele: verifică numărul de județe, golurile, suprapunerile și distanțele cunoscute.
3. Actualizează data versiunii în `NOTICE` și adaugă o linie în CHANGELOG. Instalările existente preiau limitele noi la prima pornire.

## Cum închid un issue

- **Rezolvat printr-un PR:** scrie în descrierea PR-ului `Rezolvă #12` sau `Closes #12`. La merge, issue-ul se închide singur, cu motivul „completed”.
- **Rezolvat fără cod** (o întrebare la care ai răspuns): **Close issue** → motivul **Close as completed**.
- **Nu se face:** **Close issue** → **Close as not planned**, cu un comentariu scurt care spune de ce. Exemple: e în afara scopului, sursa nu trece auditul, nu se poate reproduce după ce ai cerut detalii și nu ai primit răspuns în 30 de zile.
- **Duplicat:** comentezi `Duplicat al #7`, apoi **Close as not planned** → **Duplicate**.

La un issue nou: pune etichetele potrivite și, dacă intră într-o versiune, milestone-ul. `good first issue` marchează ce poate face cineva nou în proiect.

## Ce fac cu o contribuție nepotrivită

| Situație | Ce faci |
|---|---|
| Idee bună, implementare care nu se potrivește | mulțumești, explici ce ar trebui schimbat; dacă autorul nu răspunde în ~30 de zile, închizi PR-ul cu un comentariu |
| În afara scopului proiectului | mulțumești, explici scopul (README, „Ce nu face”) și închizi |
| Sursă fără audit sau care ocolește protecții | trimiți la docs/surse.md și închizi PR-ul; auditul continuă într-un issue |
| Date reale ale surselor, parole, tokenuri sau date personale în PR | ceri eliminarea imediată; dacă a ajuns un secret pe `main`, consideră-l compromis și cere rotirea lui |
| Spam | închizi și marchezi; la nevoie, **Report** |
| Comportament ofensator | aplici [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md): ascunzi comentariul (**…** → **Hide**), avertizezi, iar la repetare blochezi utilizatorul (**Settings** → **Moderation options** → **Blocked users**) |
| Discuție scăpată de sub control | **Lock conversation** în issue sau PR |

Nu ești obligat să accepți nimic. Un „nu, mulțumesc” politicos, cu un motiv, e un răspuns corect.

## Probleme de securitate

Rapoartele vin prin **Security** → **Advisories**, privat (vezi [SECURITY.md](../SECURITY.md)):

1. Răspunde în 7 zile și confirmă primirea.
2. Reprodu problema. Discuția rămâne în advisory, nu în issues publice.
3. Repară: din advisory poți crea un **temporary private fork** în care lucrezi corectura fără să fie publică.
4. Fă release-ul cu corectura, apoi publică advisory-ul (**Publish advisory**) și menționează-l pe cel care a raportat, dacă vrea.

Dacă GitHub semnalează un secret (secret scanning) sau o dependență vulnerabilă (Dependabot alerts), tratează-le la fel de prioritar.

## Reguli de bun-simț

- Fiecare schimbare de pe `main` trebuie să poată fi lansată: nu lăsa `main` stricat.
- Răspunde la issues și PR-uri, chiar și cu „le văd în weekend”.
- Notează deciziile importante în issue-ul unde s-au luat, ca să poată fi găsite mai târziu.
