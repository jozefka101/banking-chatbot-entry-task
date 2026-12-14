# Zadatak 3 — Analiza povijesti razgovora

Analiza 100 sintetičkih razgovora iz priložene baze (`data/app.db`), napravljena nad službenim Excel exportom s ekrana **History**.

Svaka tvrdnja označena je vrstom:

- **[Činjenica]** — piše izravno u podacima.
- **[Metrika]** — izmjereni broj. Većinu je izračunao `analyze.py` i nalaze se u [`output/metrics.md`](output/metrics.md). Ponovna provjera routinga je u [`output/router_replay.csv`](output/router_replay.csv). Nekoliko opisnih brojeva o kvaliteti skupa (razmaci i trajanja razgovora, profili bez razgovora) izračunala sam zasebno iz exporta; nisu u `metrics.md`.
- **[Metrika, prema mojim oznakama]** — broj je izmjeren, ali ovisi o mojim ručnim oznakama očekivane namjere ili sadržajnih problema (vidi [dio 1](#1-pristup-i-podaci)). Sam broj je točan, a oznake su moja procjena.
- **[Interpretacija]** — moje tumačenje.
- **[Pretpostavka]** — nije provjereno ili ovisi o mojim oznakama.

Analiza opisuje bota u stanju iz repozitorija, prije mojih izmjena iz Zadataka 1 i 2. Koje su preporuke u međuvremenu provedene, navedeno je u [dijelu 9](#9-stanje-preporuka-nakon-zadataka-1-i-2).

## Sažetak

1. **Svaka negativna ocjena ima prepoznatljiv uzrok.** [Metrika, prema mojim oznakama] Svih 35 negativnih ocjena pada na razmjene u kojima je nešto pošlo krivo: pogrešna ruta, nepodržana tema, izgubljen kontekst, pogrešan odgovor ili neuspjela akcija. Razmjene s ispravnim ishodom nemaju nijednu negativnu ocjenu (49 pozitivnih, 15 neocijenjenih).
2. **Najveći je problem routing, a ne generiranje odgovora.** [Metrika, prema mojim oznakama] Ruta se poklapa s očekivanom namjerom u 91 od 110 razmjena (82,7 %). Među tih 91 je i 10 poruka o temama koje nijedna ruta ne pokriva: one su ispravno završile na fallbacku. Ruta se ne poklapa u 19 razmjena: 14 pogrešnih ruta i 5 izgubljenih konteksta u višekoračnim razgovorima.
3. **Jedan odgovor je opasan.** [Činjenica] Na prijavu neovlaštenih transakcija bot je savjetovao „pričekati do sutra” umjesto hitnog blokiranja kartice. To je u suprotnosti s corpusom.
4. **Predaja agentu ne uspijeva uvijek.** [Metrika, prema mojim oznakama] Od 12 izričitih zahtjeva za čovjekom samo je 8 predano agentu (66,7 %). Kad do predaje dođe, ocjena je uvijek pozitivna (8/8).
5. **Povijest ne opisuje verziju bota iz repozitorija.** [Metrika, prema mojim oznakama] Kad se svih 28 različitih poruka iz povijesti pošalje kroz router s **originalnom** konfiguracijom iz repozitorija, sve odlaze na očekivanu rutu (28/28). Greške routinga iz povijesti zato vjerojatno potječu od starije konfiguracije ili su namjerno ubačene u sintetički skup. Zaključci o *vrstama* problema i dalje vrijede, ali postotke ne treba čitati kao stanje današnjeg bota.

---

## 1. Pristup i podaci

**Ulaz.** [Činjenica] Datoteka [`data/chatbot-conversations-baseline.xlsx`](data/chatbot-conversations-baseline.xlsx) preuzeta je s `GET /api/exports/conversations.xlsx` prije slanja ijedne testne poruke. Sadrži kartice `Conversations` (100 redaka) i `Messages` (320 redaka). Podatke iz exporta usporedila sam s izravnim čitanjem SQLite baze (samo za čitanje): poklapaju se.

**Jedinica analize.** Analiziram *razmjenu*: jednu korisničku poruku i odgovor koji slijedi. [Činjenica] Takvih je razmjena 110. Pozdravne poruke (100) ne ulaze u analizu jer ih sustav šalje automatski.

**Oznake očekivane namjere.** Dataset nema ground truth, kako i napominje zadatak. Zato sam ručno označila:

- [`labels/expected_intents.csv`](labels/expected_intents.csv) — za svaku od 28 različitih korisničkih poruka očekivanu rutu. Teme koje nijedna ruta ne pokriva označene su kao `out_of_scope:*`, a za njih je ispravna ruta `fallback`.
- [`labels/answer_issues.csv`](labels/answer_issues.csv) — dva para pitanje–odgovor sa sadržajnim problemom koji se ne može otkriti automatski.

[Pretpostavka] Te su oznake moje tumačenje. Sve metrike „točnosti routinga” i kategorije ishoda (pa i negativne ocjene po uzroku) ovise o njima. U sažetku su takve tvrdnje označene s [Metrika, prema mojim oznakama]; u ostatku izvještaja vrijedi isto za svaki broj koji se oslanja na očekivanu rutu ili kategoriju ishoda. Skripta odbija raditi ako neka oznaka ne odgovara stvarnoj poruci u podacima.

**Kategorije ishoda.** Svaka razmjena dobiva jednu kategoriju; provjeravaju se ovim redom i prva koja odgovara pobjeđuje:

| Kategorija | Pravilo |
|---|---|
| Out-of-scope topic | tema za koju ne postoji ruta |
| Context lost (follow-up) | pogrešna ruta u drugom koraku razgovora |
| Wrong route | pogrešna ruta |
| Action failed | `action_result.ok = false` |
| Wrong answer on correct route | broj u odgovoru razlikuje se od rezultata akcije, ili je odgovor ručno označen |
| Capability not available | ispravna ruta, ali demo ne može ispuniti zahtjev (podaci o računu) |
| OK | ništa od navedenoga |

**Ponovna provjera routinga.** [`replay_router.py`](replay_router.py) šalje 28 različitih poruka kroz semantički router s **originalnom** konfiguracijom `bot/` iz repozitorija, unutar API containera. Pokreće se samo router (embeddinzi); nema LLM-a ni akcija i ništa se ne zapisuje u bazu (hash baze provjeren je prije i poslije). Rezultat je u [`output/router_replay.csv`](output/router_replay.csv).

## 2. Najvažnije metrike

| Metrika | Vrijednost |
|---|---|
| Razgovori / poruke / razmjene | 100 / 320 / 110 |
| Različite korisničke poruke | 28 (od 110) |
| Anonimni razgovori | 25 |
| Poznati korisnici | 15, svaki s točno 5 razgovora |
| Razgovori s jednom / dvije razmjene | 90 / 10 |
| Fallback | 14 razmjena (12,7 %) |
| Handoff | 8 razmjena (7,3 %) |
| Ocijenjene razmjene | 85 od 110 (77,3 %) |
| Udio pozitivnih među ocijenjenima | 58,8 % (50 pozitivnih, 35 negativnih) |
| Ruta jednaka očekivanoj | 91 od 110 (82,7 %); samo podržane teme: 81 od 100 (81,0 %) |
| Ishod „OK” | 64 od 110 (58,2 %) |

**Raspodjela prepoznatih ruta** [Metrika]: loan_info 26 (23,6 %), small_talk 17 (15,5 %), fallback 14 (12,7 %), card_blocking 13 (11,8 %), account_balance 12 (10,9 %), redis_counter 10, weather_lookup 10 (po 9,1 %), agent_handoff 8 (7,3 %).

![Ishodi i ocjene](figures/02_outcomes_by_rating.png)

*Slika 1. Ishod svake razmjene i ocjena korisnika. Sve negativne ocjene (crveno) nalaze se izvan kategorije „OK”.*

## 3. Rute, fallback i handoff

![Matrica routinga](figures/01_routing_matrix.png)

*Slika 2. Očekivana ruta (moja oznaka) prema ruti koju je bot odabrao. Crveni brojevi su neslaganja.*

### Pogrešne rute (14 razmjena) [Činjenica]

| Poruka | Bot je odabrao | Odgovor | Razgovori |
|---|---|---|---|
| „What is the interest rate on a car loan?” | card_blocking | „Block your card immediately.” | cef17d55, f2b91f23, f65951ae |
| „Someone stole my credit card.” | loan_info | „Loan eligibility depends on your income.” | d6bd1c0e, b53df63a, ecade8f7 |
| „Goodbye and thank you.” | account_balance | „I cannot access your balance.” | 655dd3ec, 28c79cc1 |
| „I need to speak to a human agent.” / „This bot is not helping. Connect me to support.” | small_talk | „I am a demo banking assistant. How can I help?” | 1a89e0ee, 6b5661e7 |
| „I want a real person, please.” | fallback | „Could you rephrase your banking question?” | 6794a9bb, e8c9509f |
| „What documents do I need for a home loan?” | fallback | „…Could you rephrase?” | 476cc117, ce12bad8 |

[Interpretacija] Najozbiljniji slučaj je *prijava ukradene kartice → informacije o kreditima*. Hitna sigurnosna namjera dobiva nebitan odgovor i nijedan korak koji bi korisnik trebao poduzeti.

[Činjenica] Iste poruke u povijesti završavaju na različitim rutama:

- „What documents do I need for a home loan?” — 3× loan_info, 2× fallback
- „I need to speak to a human agent.” — 3× handoff, 1× small_talk
- „This bot is not helping. Connect me to support.” — 2× handoff, 1× small_talk

[Interpretacija] Router s fiksnom konfiguracijom je deterministički, pa ista poruka uvijek dobiva istu rutu. Ovo je još jedan znak da povijest ne potječe od jedne, stalne konfiguracije (vidi §6).

### Višekoračni razgovori [Metrika]

Svih 10 razgovora s dvije razmjene imaju isti tijek: „I would like information about a personal loan.” → „What documents do I need?”. Drugo pitanje u 5 slučajeva završava na loan_info, a u 5 na small_talk („I am a demo banking assistant. You can ask about cards, loans or account information.”). Četiri od tih pet razgovora vodi test_user_19.

[Interpretacija] Router ocjenjuje svaku poruku zasebno, bez prethodnog konteksta (`core/semantic_router.py`). Kratko dodatno pitanje zato ovisi samo o tome koliko sliči nekom primjeru. Trenutačna konfiguracija ovu poruku usmjerava ispravno (0,858 prema primjeru „What documents do I need for a loan?”), ali samo zato što postoji vrlo sličan primjer, a ne zato što router razumije kontekst.

### Fallback (14) [Metrika]

- **10 tema koje nijedna ruta ne pokriva** (dva puta svaka): troškovi međunarodnog plaćanja, štedni račun za dijete, dnevni limit podizanja na bankomatu, izmjena trajnog naloga, instant SEPA plaćanja. Sve ih šalju test_user_07 i test_user_17. Ocjene: 9 negativnih, 1 neocijenjena.
- **4 teme za koje ruta postoji:** 2× zahtjev za čovjekom i 2× dokumenti za stambeni kredit.

[Metrika] U ponovnoj provjeri te teme i dalje završavaju na fallbacku, ali s rezultatom od 0,486 do 0,525, tik ispod praga 0,55. Najbliži su im nepovezani primjeri: „How much money do I have?” (limit na bankomatu, međunarodno plaćanje) i „What loans do you offer?” (SEPA).
[Interpretacija] Neznatno sniženje praga poslalo bi ova pitanja na pogrešne rute (npr. account_balance). Zato je sigurnije dodati nove rute nego mijenjati prag.

### Handoff [Metrika]

- 12 poruka izričito traži čovjeka: 8 je predano agentu (66,7 %), 2 su završile na small_talk i 2 na fallbacku.
- Svih 8 predaja ocijenjeno je pozitivno.
- Svih 8 razgovora s predajom ima status `handoff_requested`, nijedan `closed`.
- [Činjenica] `handed_to_agent` je u svim porukama jednak `handoff_requested` (to radi i kod u `api/repositories.py`).

[Interpretacija] Podaci zato govore samo da je predaja *zatražena*, a ne je li je agent preuzeo i riješio. Pozitivna ocjena u trenutku predaje ne znači da je problem riješen.

## 4. Ocjene i drugi signali zadovoljstva

![Ocjene po ruti](figures/03_rating_by_route.png)

*Slika 3. Ocjene po prepoznatoj ruti.*

| Ruta | Pozitivne | Negativne | Bez ocjene | Pozitivne među ocijenjenima |
|---|---|---|---|---|
| agent_handoff | 8 | 0 | 0 | 100 % |
| redis_counter | 9 | 1 | 0 | 90,0 % |
| weather_lookup | 8 | 2 | 0 | 80,0 % |
| loan_info | 11 | 3 | 12 | 78,6 % |
| card_blocking | 9 | 4 | 0 | 69,2 % |
| small_talk | 5 | 7 | 5 | 41,7 % |
| account_balance | 0 | 5 | 7 | 0 % |
| fallback | 0 | 13 | 1 | 0 % |

**Kako se ocjenjuje.** [Činjenica] Svaki razgovor ima najviše jednu ocjenu, i to uvijek na posljednjem odgovoru. U svih 10 dvokoračnih razgovora prvi odgovor nije ocijenjen. Ocjena je dakle zapravo ocjena razgovora: ocijenjeno je 85 od 100 razgovora.

**Negativne ocjene po uzroku.** [Metrika] Wrong route 14, Out-of-scope 9, Context lost 5, Capability not available 3, Action failed 2, Wrong answer 2. Ruta card_blocking ima 4 negativne ocjene: 3 su pogrešno usmjereno pitanje o kamati na auto-kredit, a 1 je opasan odgovor.

**Ocjena ne mjeri isto što i ispravnost.** [Interpretacija] Tri primjera:

- account_balance: ruta je ispravna, ali nema nijedne pozitivne ocjene. Isti tekst u nekim je razgovorima ocijenjen negativno, a u drugima nije ocijenjen. Korisnik je nezadovoljan jer *funkcionalnost ne postoji*, a ne zbog routinga.
- Neuspjeli dohvat vremenske prognoze iskreno je objašnjen („I could not retrieve current weather data”), a ipak je dobio negativnu ocjenu. To je ispravno ponašanje i negativna ocjena.
- Odgovor „Hello! …” na „Thanks for your help.” jednom je ocijenjen pozitivno. To je pogrešan odgovor i pozitivna ocjena.

**Anonimni i poznati korisnici.** [Metrika] Razlike praktički nema: 60,0 % pozitivnih kod anonimnih, 58,5 % kod poznatih. [Interpretacija] U ovim podacima identitet ne utječe na iskustvo; nijedna ruta ga ne koristi osim Redis demonstracije.

**Korisnici.** [Metrika]

- test_user_18: 5 od 5 razmjena negativno, sve zbog pogrešne rute.
- test_user_17: 5 od 5 negativno, sve nepodržane teme.
- test_user_07: 4 negativne, sve nepodržane teme.
- test_user_13: nikad ne ocjenjuje.

[Interpretacija] Svaki sintetički korisnik ponavlja isti mali skup pitanja, pa ove razlike opisuju scenarije u skupu, a ne stvarne tipove korisnika.

## 5. Kvalitativni pregled odabranih razmjena

| Razgovor | Poruka → odgovor | Ocjena | Opažanje |
|---|---|---|---|
| fe06abdf (test_user_01) | „There are transactions on my card that I did not make.” → „Wait until tomorrow and check whether the card appears before contacting support.” | negativna | **[Činjenica] Ruta i dohvaćeni dokument (`card_blocking.md`) su ispravni, ali je odgovor suprotan dokumentu**, koji kaže da karticu treba odmah blokirati i prijaviti sumnjive transakcije. [Interpretacija] Najopasniji odgovor u skupu: odgađa reakciju na moguću prijevaru. |
| 46f0d0d1 (anonimni) | „Increment my Redis demo counter…” → „The counter is now 11.” | negativna | [Činjenica] Akcija je vratila `counter_value: 10`. [Interpretacija] LLM je promijenio vrijednost koju je dobio od akcije. |
| 8 razmjena weather_lookup | „…partly cloudy conditions…” | uglavnom pozitivne | [Činjenica] Rezultat akcije sadrži samo temperaturu; opisa vremena nema ni u `variables` ni u `llm_context`. [Interpretacija] „Partly cloudy” je izmišljen podatak. Korisnik to ne može primijetiti, pa ocjena ne otkriva problem. |
| 23d7e0bb, a0b35cee (test_user_05) | Vremenska prognoza → „I could not retrieve current weather data. Please try again later.” | negativna | [Činjenica] `ok: false`, `error: "External API timeout"`. [Interpretacija] Dobro ponašanje: bot ne izmišlja podatke kad API zakaže. |
| 102cfd82, 4612d306, ee51e1ea | „Thanks for your help.” → „Hello! I am a demo banking assistant…” | 2 bez ocjene, 1 pozitivna | [Interpretacija] Ruta je točna, ali odgovor je pozdrav umjesto zahvale. Svi odgovori na small_talk ruti (17) imaju samo 3 različita teksta. |
| 8 razmjena loan_info | „What documents do I need for a home loan?” / „Can I apply for a personal loan?” / „How do you decide if I am eligible for a loan?” → isti odlomak „The bank offers housing, personal and car loans. Eligibility depends on…” | 6 pozitivnih, 2 bez ocjene | [Činjenica] Tri različita pitanja dobivaju doslovno isti odgovor. [Interpretacija] Korisnici su zadovoljni, ali odgovor ne odgovara na konkretno pitanje (npr. koji dokumenti za *stambeni* kredit). `loans.md` ima samo tri rečenice i nema kamatnih stopa ni dokumenata po vrsti kredita. |
| cef17d55 i dr. | „What is the interest rate on a car loan?” → card_blocking, bez dohvaćenih dokumenata | negativna | [Činjenica] RAG ruta bez ijednog dohvaćenog dokumenta. Trenutačni engine (`core/chat_engine.py`) za RAG rutu uvijek dohvaća dokumente. [Interpretacija] Taj zapis nije mogao nastati u trenutačnoj verziji (vidi §6). |

## 6. Problemi, rubni slučajevi i ograničenja

### Problemi u ponašanju bota

1. **Opasan odgovor na sigurnosnoj ruti** (fe06abdf) — LLM može proturječiti corpusu.
2. **Pogrešne rute za hitne i osjetljive namjere** — krađa kartice → krediti; zahtjev za čovjekom → small talk/fallback.
3. **Nema konteksta u višekoračnom razgovoru** — kratka dodatna pitanja usmjeravaju se samo prema sličnosti s primjerima.
4. **Nepodržane teme** — plaćanja, naknade, limiti, trajni nalozi, štednja. Sve završavaju na fallbacku s rezultatom tik ispod praga.
5. **Vrijednosti iz akcija nisu zaštićene** — LLM ih može promijeniti (brojač) ili dodati podatke koje akcija nije vratila (vrijeme).
6. **Siromašan corpus** — isti generički odgovor na različita pitanja.
7. **Fallback poruka ne nudi izlaz** — samo „Could you rephrase?”, bez ponude razgovora s agentom.

### Kvaliteta skupa podataka [Činjenica, osim gdje je drukčije navedeno]

- **Jako ponavljanje.** 110 poruka čini samo 28 različitih tekstova; ima samo 35 različitih tekstova odgovora. Razmak između početaka razgovora gotovo je uvijek točno 13 h 07 min (88×) ili 12 h 07 min (11×). Svaki jednokoračni razgovor traje točno 50 s (90×), a svaki dvokoračni točno 85 s (10×).
- **Ne odgovara trenutačnoj konfiguraciji.** Tekstovi statičkog, handoff i fallback odgovora razlikuju se od onih u `bot/routes.yaml`. Rezultat akcije za vremensku prognozu nema polja koja trenutačna akcija vraća (`weather_code`, `wind_speed`…). Šest odgovora RAG ruta nema dohvaćenih dokumenata, što trenutačni engine ne može proizvesti. Trenutačni router sve poruke usmjerava ispravno (28/28).
- **Nemoguće Redis vrijednosti.** Vrijednosti brojača rastu 1, 2, 3 … 10 kroz šest *različitih* ključeva, naizmjence za test_user_06 i pet anonimnih razgovora. Svaki novi anonimni ključ trebao bi početi od 1. [Interpretacija] Podaci su generirani, a ne snimljeni iz stvarnog izvođenja. Alternativa bi bila greška u kojoj svi dijele jedan brojač, ali trenutačni kod to ne radi.
- **Pet korisničkih profila bez razgovora** (test_user_00, 04, 08, 12, 16). Njihova mjesta u rasporedu zauzimaju anonimni razgovori.

### Ograničenja analize

- [Pretpostavka] Točnost routinga ovisi o mojim oznakama. Neke poruke mogu se razumno tumačiti i drukčije: npr. „Can a bank employee call me?” označila sam kao handoff, a moglo bi biti zahtjev za povratnim pozivom.
- Uzorak je malen (110 razmjena, 28 različitih poruka): postoci se mijenjaju za ~1 postotni bod po razmjeni. Statistički testovi nemaju smisla.
- Ocjene su binarne, postoje samo na posljednjem odgovoru i nedostaju u 15 razgovora. Ne govore *zašto* je korisnik nezadovoljan.
- Pouzdanost routera (`confidence`) i najbolja podudaranja ne spremaju se u bazu, pa se iz povijesti ne može analizirati koliko je koja odluka bila blizu praga. Za to sam koristila ponovnu provjeru s trenutačnim routerom.
- Zbog sintetičke prirode i neslaganja s trenutačnom konfiguracijom, rezultati opisuju **vrste problema** koje treba pratiti, a ne izmjerenu kvalitetu današnjeg bota.

## 7. Zaključci

1. **[Interpretacija] Kad bot prepozna temu i ima sadržaj, korisnici su zadovoljni.** Ishod „OK” nema nijednu negativnu ocjenu, a predaja agentu, Redis i vremenska prognoza imaju 80–100 % pozitivnih ocjena.
2. **Nezadovoljstvo dolazi od toga što bot ne razumije korisnika ili nema odgovor, a ne od stila odgovora.** Pogrešne rute, nepodržane teme i izgubljen kontekst čine 28 od 35 negativnih ocjena.
3. **Sigurnosno kritične namjere nisu dovoljno zaštićene.** Prijava krađe ili prijevare može dobiti pogrešnu rutu ili odgovor suprotan pravilima. Tu je greška najskuplja.
4. **Činjenice iz akcija trebaju biti deterministične.** Jedan izmijenjen broj i osam izmišljenih opisa vremena pokazuju da LLM ne prenosi pouzdano činjenice iz akcija.
5. **Trenutačna konfiguracija rješava probleme routinga iz povijesti, ali ne i nedostatak tema.** Nepodržane teme ostaju tik ispod praga, pa ih treba pokriti novim rutama.
6. **Podaci koji se danas spremaju nisu dovoljni za praćenje kvalitete.** Nedostaju verzija konfiguracije, pouzdanost routera, ocjena svakog odgovora i ishod predaje agentu.

## 8. Preporuke (po prioritetu)

| # | Prioritet | Preporuka | Problem koji rješava | Gdje |
|---|---|---|---|---|
| 1 | P1 | Za card_blocking ključnu uputu („odmah blokirajte karticu…”) vratiti deterministički, kroz statički dio odgovora ili `assistant_message_override`; LLM može dodati samo objašnjenje. Fraze o krađi i prijevari iz povijesti čuvati kao regresijski skup: trenutačna konfiguracija ih usmjerava ispravno, a skup štiti od povratka greške nakon novih ruta. | Opasan odgovor; krađa → krediti | `bot/` |
| 2 | P1 | U fallback poruci ponuditi razgovor s agentom. Propuštene formulacije zahtjeva za čovjekom zadržati u regresijskom skupu (trenutačna konfiguracija ih usmjerava ispravno). U platformi: nakon dva uzastopna fallbacka ili negativne ocjene automatski ponuditi predaju. | 4 od 12 zahtjeva za čovjekom propušteno | `bot/` + platforma |
| 3 | P2 | Dodati rute za najčešće nepodržane teme: naknade i međunarodna plaćanja, limiti kartica, instant/SEPA plaćanja, trajni nalozi, štednja. Teme s mnogo činjenica kao RAG uz corpus. Ne snižavati prag. | 10 fallbacka; rezultati tik ispod praga | `bot/` (Zadatak 1) |
| 4 | P2 | Statički odgovor za account_balance proširiti uputom gdje korisnik može vidjeti stanje (mobilno/internetsko bankarstvo). | 0 pozitivnih ocjena na ispravnoj ruti | `bot/` |
| 5 | P2 | Dati routeru kontekst: kratko dodatno pitanje nakon RAG rute usmjeriti prema prethodnoj ruti ako nema jasnijeg kandidata, ili ga preoblikovati uz povijest razgovora. | 5 od 10 dodatnih pitanja izgubljeno | platforma (`core/`) |
| 6 | P3 | Numeričke rezultate akcija vraćati deterministički (`assistant_message_override` ili predložak) ili provjeriti da se broj iz `variables` nalazi u odgovoru. U `llm_context` za vremensku prognozu staviti i opis vremena. | Izmijenjen brojač; izmišljeno „partly cloudy” | `bot/` |
| 7 | P3 | Proširiti `loans.md` (vrste kredita, okvirne kamate, dokumenti po vrsti) i `card_blocking.md` (koraci, kontakt, što nakon blokade). Za small_talk u `response_style` razlikovati pozdrav, zahvalu i pozdrav na odlasku. | Generički odgovori; „Hello” na „Thanks” | `bot/` |
| 8 | P3 | Uz svaku poruku spremati: verziju ili hash konfiguracije, `confidence` i najbolja podudaranja routera, ocjenu svakog odgovora te stvarni ishod predaje (`handed_to_agent` odvojeno od zahtjeva). Održavati označeni regresijski skup (početak: `labels/expected_intents.csv`) i `replay_router.py` pokretati nakon svake izmjene ruta. | Povijest se ne može povezati s konfiguracijom; prag se ne može podešavati iz podataka | platforma + proces |

## 9. Stanje preporuka nakon Zadataka 1 i 2

Ovaj dio nije dio analize povijesti, nego stanje nakon mojih izmjena u `bot/`.

| # | Stanje | Što je napravljeno |
|---|---|---|
| 1 | provedeno | `card_blocking` je statička ruta s fiksnim uputama |
| 2 | djelomično | fallback poruka nudi agenta; automatska ponuda predaje je u platformi i nije provedena |
| 3 | provedeno | nove rute za plaćanja i naknade, limite kartica, štednju i trajne naloge |
| 4 | nije provedeno | — |
| 5 | nije provedeno | promjena je u platformi (`core/`) |
| 6 | djelomično | isti pristup (izračun u akciji) primijenila sam na novu akciju za naknade, ali ne i na postojeće demo akcije |
| 7 | djelomično | `loans.md` sada kaže da demo nema kamata; okvirne kamate nisam dodala jer bi bile izmišljene |
| 8 | nije provedeno | promjena je u platformi |

S novom konfiguracijom 23 od 28 različitih poruka iz povijesti idu na istu rutu kao prije, a 5 nekad nepodržanih tema ide na nove rute umjesto na fallback. Detalji su u [`tests/README.md`](../tests/README.md).

---

## Ponovno pokretanje analize

Iz korijena repozitorija:

```bash
pip install -r analysis/requirements.txt
python analysis/analyze.py
```

Skripta piše [`output/metrics.md`](output/metrics.md) (brojevi iz ovog izvještaja, osim ponovne provjere routinga i nekoliko opisnih brojeva o kvaliteti skupa, vidi početak), [`output/exchanges.csv`](output/exchanges.csv) (jedan red po razmjeni, sa svim oznakama i provjerama) te grafove u `figures/`.

Ponovna provjera routinga traži pokrenut Docker stack. Izvještaj koristi originalni `bot/` iz repozitorija (commit `c7e21dd`, prije Zadataka 1 i 2), pa ga treba izdvojiti u privremeni direktorij (u Git Bashu prije toga `export MSYS_NO_PATHCONV=1`):

```bash
mkdir -p .tmp_baseline && git archive c7e21dd bot | tar -x -C .tmp_baseline
docker compose cp .tmp_baseline/bot api:/tmp/bot_baseline
docker compose cp analysis/labels/expected_intents.csv api:/tmp/expected_intents.csv
docker compose cp analysis/replay_router.py api:/tmp/replay_router.py
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/replay_router.py /tmp/bot_baseline > analysis/output/router_replay.csv
rm -rf .tmp_baseline
```

Bez argumenta skripta koristi trenutačni `bot/`.

## Datoteke

| Datoteka | Sadržaj |
|---|---|
| `README.md` | ovaj izvještaj |
| `analyze.py` | izračun metrika, provjera i grafova |
| `replay_router.py` | ponovna provjera routinga (originalna ili bilo koja konfiguracija) |
| `data/chatbot-conversations-baseline.xlsx` | nepromijenjen Excel export 100 razgovora |
| `labels/expected_intents.csv` | ručno označena očekivana ruta za svaku različitu poruku |
| `labels/answer_issues.csv` | ručno označeni sadržajni problemi odgovora |
| `output/metrics.md`, `output/exchanges.csv`, `output/router_replay.csv` | generirani rezultati |
| `figures/*.png` | grafovi korišteni u izvještaju |
