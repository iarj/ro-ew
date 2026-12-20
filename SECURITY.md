# Securitate

## Versiuni întreținute

Primesc corecturi de securitate doar ultima versiune publicată și ramura `main`.

## Cum raportezi o problemă

**Nu deschide un issue public.** Folosește raportarea privată a GitHub:

1. Mergi la tab-ul **Security** al repo-ului.
2. Alege **Report a vulnerability**.
3. Descrie problema, pașii de reproducere, versiunea și impactul.

Raportul e vizibil doar pentru tine și pentru mentenanți.

Ce urmează: confirm primirea în cel mult 7 zile și îți spun dacă problema se confirmă. Corectura se publică într-o versiune nouă, cu un GitHub Security Advisory. Te menționez în advisory, dacă vrei.

## Ce intră și ce nu

Intră, de exemplu: injecție SQL, XSS în paginile web, citirea fișierelor de pe server, scurgerea parolelor din `.env`, o dependență vulnerabilă care chiar se folosește.

Nu intră:

- **Lipsa autentificării.** Aplicația e făcută pentru rețeaua locală și nu are autentificare, intenționat. Nu o expune pe internet fără un proxy cu autentificare.
- Datele greșite sau întârziate de la surse: deschide un issue obișnuit.
- Probleme ale surselor externe: raportează-le operatorului sursei.

## Date sensibile

Nu pune în issues, pull requests sau loguri: parole, tokenuri, conținutul `.env`, adresele IP sau numele mașinilor tale.
