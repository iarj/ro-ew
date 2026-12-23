// Harta de fundal, comună pentru harta live și istoric. URL-ul și atribuirea vin din .env (HARTA_URL, HARTA_ATRIBUIRE).
// surseDate: atribuirea datelor afișate de pagină; rămâne vizibilă oricare ar fi harta de fundal.
async function adaugaFundal(harta, surseDate) {
  harta.attributionControl.addAttribution(surseDate);
  for (;;) {
    try {
      const r = await fetch("/api/v1/harta");
      if (!r.ok) throw new Error(r.status);
      const { url, atribuire } = await r.json();
      harta.attributionControl.removeAttribution(surseDate);
      L.tileLayer(url, { maxZoom: 15, attribution: atribuire + " · " + surseDate }).addTo(harta);
      return;
    } catch (e) {
      // Fără alt fundal de rezervă: ar trimite cereri la un furnizor pe care administratorul nu l-a ales.
      console.warn("harta de fundal nu s-a putut încărca; se reîncearcă:", e);
      await new Promise((gata) => setTimeout(gata, 20000));
    }
  }
}
