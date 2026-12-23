CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS judete (
    cod  text PRIMARY KEY,
    nume text NOT NULL,
    geom geometry(Geometry, 4326) NOT NULL
);
CREATE TABLE IF NOT EXISTS granita (
    id   int PRIMARY KEY CHECK (id = 1),
    geom geometry(Geometry, 4326) NOT NULL
);

-- Ce a spus sursa, neschimbat. O versiune nouă a aceluiași element e un rând nou.
CREATE TABLE IF NOT EXISTS brut (
    id           bigserial PRIMARY KEY,
    sursa        text NOT NULL,
    id_extern    text NOT NULL,
    amprenta     text NOT NULL,
    publicat_la  timestamptz,
    observat_la  timestamptz,
    colectat_la  timestamptz NOT NULL DEFAULT now(),
    continut     jsonb NOT NULL,
    UNIQUE (sursa, id_extern, amprenta)
);
CREATE INDEX IF NOT EXISTS brut_colectat ON brut (colectat_la);

CREATE TABLE IF NOT EXISTS evenimente (
    id           bigserial PRIMARY KEY,
    cheie        text NOT NULL UNIQUE,          -- sursa:id_extern
    tip          text NOT NULL,                 -- aerian, mentiune, alerta_ua, incalcare_ro, comunicat, meteo, seism, aeronava
    subtip       text,
    titlu        text NOT NULL,
    stare        text NOT NULL DEFAULT 'activ', -- activ, inchis, expirat, corelat
    incredere    text NOT NULL,                 -- osint, oficial_ua, oficial_ro, instrument
    geom         geometry(Geometry, 4326),
    zona         smallint,                      -- 0 în țară, 1 sub ZONA1_KM, 2 sub ZONA2_KM, NULL în afară
    distanta_km  real,
    judet        text,
    publicat_la  timestamptz,                   -- când a publicat sursa
    observat_la  timestamptz NOT NULL,          -- când s-a întâmplat, după sursă
    colectat_la  timestamptz NOT NULL DEFAULT now(),
    actualizat_la timestamptz NOT NULL DEFAULT now(),
    expira_la    timestamptz,
    detalii      jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS evenimente_activ ON evenimente (tip) WHERE stare = 'activ';
CREATE INDEX IF NOT EXISTS evenimente_geom ON evenimente USING gist (geom);
CREATE INDEX IF NOT EXISTS evenimente_timp ON evenimente (observat_la DESC);

-- Proveniența: ce surse susțin un eveniment.
CREATE TABLE IF NOT EXISTS eveniment_surse (
    eveniment_id bigint NOT NULL REFERENCES evenimente(id) ON DELETE CASCADE,
    sursa        text NOT NULL,
    referinta    text NOT NULL DEFAULT '',
    adaugat_la   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (eveniment_id, sursa, referinta)
);

CREATE TABLE IF NOT EXISTS colectori (
    nume              text PRIMARY KEY,
    interval_s        int NOT NULL,
    critic            boolean NOT NULL DEFAULT false,
    ultima_incercare  timestamptz,
    ultimul_succes    timestamptz,
    esecuri           int NOT NULL DEFAULT 0,
    eroare            text
);

-- 0.2: prima observare (pentru măsurarea întârzierii) și statistica fiecărui colector.
ALTER TABLE evenimente ADD COLUMN IF NOT EXISTS prima_observare timestamptz;
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS latenta_ms int;
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS elemente int;
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS incercari bigint NOT NULL DEFAULT 0;
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS esecuri_total bigint NOT NULL DEFAULT 0;
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS ultimul_esec timestamptz;

-- 0.4: din ce versiune a fișierului judete.geojson vin limitele (SHA-256).
ALTER TABLE granita ADD COLUMN IF NOT EXISTS amprenta text;
-- 0.4: colectoare oprite din COLECTORI_DEZACTIVATI.
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS dezactivat boolean NOT NULL DEFAULT false;

-- 0.3: istoric.
-- Distanța până la fiecare județ aflat sub ZONA2_KM, {cod: km}; km = null înseamnă „asociat fără poziție”
-- (de exemplu o intrare în spațiul aerian fără loc, asociată județelor de la granița de est).
ALTER TABLE evenimente ADD COLUMN IF NOT EXISTS judete jsonb;
CREATE INDEX IF NOT EXISTS evenimente_judete ON evenimente USING gin (judete);

-- Fiecare versiune a unui eveniment: poziție, stare, expirare. inregistrat_la = când a aflat aplicația.
-- Rândurile reconstruite (din brut, pentru perioada dinainte de 0.3) au reconstruit = true.
CREATE TABLE IF NOT EXISTS evenimente_istoric (
    id            bigserial PRIMARY KEY,
    eveniment_id  bigint NOT NULL REFERENCES evenimente(id) ON DELETE CASCADE,
    inregistrat_la timestamptz NOT NULL DEFAULT now(),
    tip           text NOT NULL,
    subtip        text,
    titlu         text NOT NULL,
    stare         text NOT NULL,
    geom          geometry(Geometry, 4326),
    zona          smallint,
    distanta_km   real,
    judete        jsonb,
    observat_la   timestamptz NOT NULL,
    expira_la     timestamptz,
    detalii       jsonb NOT NULL DEFAULT '{}',
    reconstruit   boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS evenimente_istoric_ev ON evenimente_istoric (eveniment_id, inregistrat_la DESC);
CREATE INDEX IF NOT EXISTS evenimente_istoric_timp ON evenimente_istoric (inregistrat_la);

CREATE OR REPLACE FUNCTION evenimente_versiune() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('roew.fara_versiune', true) = 'on' THEN
        RETURN NULL;  -- completări făcute de aplicație (de exemplu județele evenimentelor din 0.2)
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.stare IS NOT DISTINCT FROM OLD.stare AND NEW.geom IS NOT DISTINCT FROM OLD.geom
       AND NEW.zona IS NOT DISTINCT FROM OLD.zona AND NEW.judete IS NOT DISTINCT FROM OLD.judete
       AND NEW.observat_la IS NOT DISTINCT FROM OLD.observat_la AND NEW.expira_la IS NOT DISTINCT FROM OLD.expira_la
       AND NEW.titlu IS NOT DISTINCT FROM OLD.titlu AND NEW.subtip IS NOT DISTINCT FROM OLD.subtip THEN
        RETURN NULL;  -- o recitire fără schimbări nu e o versiune nouă
    END IF;
    INSERT INTO evenimente_istoric (eveniment_id, tip, subtip, titlu, stare, geom, zona, distanta_km, judete,
                                    observat_la, expira_la, detalii)
    VALUES (NEW.id, NEW.tip, NEW.subtip, NEW.titlu, NEW.stare, NEW.geom, NEW.zona, NEW.distanta_km, NEW.judete,
            NEW.observat_la, NEW.expira_la, NEW.detalii);
    RETURN NULL;
END $$;
-- Aeronavele ADS-B se mută la fiecare citire și se șterg după 2 zile: nu se versionează.
CREATE OR REPLACE TRIGGER evenimente_versiune AFTER INSERT OR UPDATE ON evenimente
    FOR EACH ROW WHEN (NEW.tip <> 'aeronava') EXECUTE FUNCTION evenimente_versiune();

-- Starea raportată pe perioade. judet NULL = nivel național (aceleași reguli ca /api/v1/stare),
-- altfel codul NUTS al județului. Un rând nou la schimbarea situației sau a colectorilor căzuți,
-- sau după o pauză a serviciului; verificat_la = ultima verificare a perioadei.
CREATE TABLE IF NOT EXISTS istoric_situatie (
    id                bigserial PRIMARY KEY,
    judet             text,
    inceput           timestamptz NOT NULL,
    verificat_la      timestamptz NOT NULL,
    situatie          text NOT NULL,
    motive            jsonb NOT NULL DEFAULT '[]',
    obiecte_aproape   int NOT NULL DEFAULT 0,   -- zona <= 1 (la nivel național: lângă graniță)
    obiecte_regiune   int NOT NULL DEFAULT 0,
    cel_mai_apropiat_km real,
    max_obiecte_aproape int NOT NULL DEFAULT 0,  -- maximele perioadei
    max_obiecte_regiune int NOT NULL DEFAULT 0,
    min_km            real,
    colectori_cazuti  text[],                    -- NULL = necunoscut (perioadă reconstruită)
    reconstruit       boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS istoric_situatie_timp ON istoric_situatie (judet, inceput);

-- 0.4: surse în observare (SURSE_OBSERVARE). Regulile, harta și istoricul nu citesc această tabelă.
-- Un rând = o țintă într-un loc, de la inregistrat_la până la vazut_la.
CREATE TABLE IF NOT EXISTS observatii (
    id             bigserial PRIMARY KEY,
    sursa          text NOT NULL,
    id_extern      text NOT NULL,
    inregistrat_la timestamptz NOT NULL DEFAULT now(),
    vazut_la       timestamptz NOT NULL DEFAULT now(),
    observat_la    timestamptz NOT NULL,          -- după sursă
    tip            text,
    stare          text NOT NULL,
    geom           geometry(Point, 4326) NOT NULL,
    zona           smallint,
    distanta_km    real,
    judete         jsonb,
    continut       jsonb NOT NULL                 -- răspunsul sursei, fără traseu
);
CREATE INDEX IF NOT EXISTS observatii_tinta ON observatii (sursa, id_extern, id DESC);
CREATE INDEX IF NOT EXISTS observatii_timp ON observatii (vazut_la);
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS observare boolean NOT NULL DEFAULT false;
ALTER TABLE colectori ADD COLUMN IF NOT EXISTS pornit_la timestamptz NOT NULL DEFAULT now();
