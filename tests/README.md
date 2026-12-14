# Testovi za Zadatke 1 i 2

Ovaj direktorij sadrži samo alate za provjeru; sama implementacija je u `bot/`. Rezultate sam podijelila na pet razina jer se međusobno ne zamjenjuju: točna ruta i točan dokument još ne znače da je odgovor točan (primjeri su u dijelu [Točnost odgovora](#3-točnost-odgovora)).

1. **Routing** — je li poruka došla na pravu rutu.
2. **RAG izvor** — je li dohvaćen pravi dokument.
3. **Točnost odgovora** — sadrži li odgovor prave činjenice i ništa netočno.
4. **Poslovna logika** — rade li pravila nagradne igre i izračun naknade.
5. **Regresija** — rade li postojeće rute i dalje.

## Pregled testova

| Datoteka | Razina | Kako se pokreće | Mijenja bazu ili Redis? |
|---|---|---|---|
| `check_routing.py` + `routing_cases.csv`, `routing_cases_holdout.csv` | 1, 5 | u API containeru | ne |
| `check_test_leakage.py` | provjera samih testova | u API containeru | ne |
| `test_transfer_fee.py` | 4 | u API containeru | ne |
| `test_contest_entry.py` | 4 | u API containeru | samo privremene Redis ključeve, koje na kraju briše |
| `e2e_chat.py` | 1, 2, 3 | s računala, kroz API | **da**: razgovori u `data/app.db` |
| `e2e_contest.py` | 4, kroz API | s računala, kroz API | **da**: razgovori u `data/app.db` i prijave u pravoj igri (`najbrzi_prst_2026`) |

## Pokretanje

Stack mora biti pokrenut (`docker compose up -d`). Nakon izmjene u `bot/` treba `docker compose restart api`, jer API konfiguraciju čita samo pri pokretanju.

U Git Bashu na Windowsima najprije treba isključiti pretvaranje putanja, inače `/tmp/...` postane Windows putanja:

```bash
export MSYS_NO_PATHCONV=1
```

Provjere u API containeru (ne pišu u bazu):

```bash
docker compose cp tests api:/tmp/tests
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/check_routing.py
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/check_routing.py bot /tmp/tests/routing_cases_holdout.csv
docker compose exec -T api uv run python /tmp/tests/check_test_leakage.py
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/test_transfer_fee.py
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/test_contest_entry.py
```

Testovi kroz pravi API (s računala, Python 3.10+, samo standardna biblioteka). Obje skripte vraćaju izlazni kod 1 ako ijedna provjera ne prođe:

```bash
python tests/e2e_chat.py --repeat 5
python tests/e2e_contest.py
```

`e2e_contest.py` stane bez ijedne prijave ako prava igra već ima zapise, da ne bi pomiješao testne i stvarne prijave.

## Vraćanje stanja nakon e2e testova

`e2e_chat.py` i `e2e_contest.py` zapisuju razgovore u bazu, a `e2e_contest.py` i prijave u Redis. Nakon njih stanje vraćam ovako:

```bash
docker compose stop api
git restore --source=HEAD --worktree -- data/app.db
docker compose exec redis redis-cli del contest:najbrzi_prst_2026:entries contest:najbrzi_prst_2026:participants
docker compose start api
```

Originalna baza ima SHA-256 `cf5c3405f441a7ca937b70983dbf1baa3e148e7b67d235f2eff39dcff139eb4d`. Naredba `del` briše samo dva ključa ove igre; `FLUSHALL` se ne koristi.

## Zadatak 1: nove rute

| Ruta | Tip | Pokriva | Zašto ovaj tip |
|---|---|---|---|
| `payments_transfers` | rag + akcija | SEPA, instant i međunarodna plaćanja, naknade, rokovi, potrebni podaci | mnogo činjenica koje je lakše održavati u dokumentu; naknadu za konkretan iznos računa akcija |
| `card_limits` | rag | limiti bankomata i plaćanja, beskontaktno plaćanje, promjena limita | odgovor ovisi o tome koji limit korisnik spominje |
| `savings_accounts` | rag | štednja po viđenju, oročena i dječja štednja, osiguranje depozita | više proizvoda s različitim kamatama i uvjetima |
| `standing_orders` | static | otvaranje, izmjena i otkazivanje trajnog naloga | postupak je uvijek isti, pa i odgovor može biti uvijek isti |

Teme sam odabrala prema analizi povijesti (Zadatak 3): svih pet bankarskih tema koje su završavale na fallbacku sada imaju rutu. Svi iznosi u dokumentima su ilustrativne demo vrijednosti. Prag (`threshold: 0.55`) i modeli nisu mijenjani.

Primjere za routing pisala sam tako da pokriju različite načine iste namjere (pitanje, izjava, kratko, dugo) i granice prema susjednim rutama: limit kartice prema blokadi, kamata na štednju prema kamati na kredit, štednja prema stanju računa i trajni nalog prema jednokratnom plaćanju.

### Izmjene postojećih ruta

- **Welcome i fallback poruka** navode nove teme, a fallback kaže kako dobiti agenta.
- **`card_blocking` je sada statička ruta.** RAG verzija je u testovima tvrdila da sama blokira karticu i tražila znamenke kartice i broj telefona. Za sigurnosno osjetljiv odgovor fiksni tekst mi se činio ispravnijim od boljeg prompta. Tekst upućuje na hitnu blokadu (mobilno bankarstvo, internetsko bankarstvo, korisnička podrška, bez izmišljenog broja telefona), kaže da asistent ne može blokirati karticu i upozorava da se podaci o kartici, PIN, CVV, lozinke i jednokratni kodovi ne dijele u chatu. Dokument `corpus/card_blocking.md` je u izvornom stanju jer ga statička ruta ne koristi.
- **`loan_info`**: `corpus/loans.md` sada izričito kaže da demo nema kamatnih stopa ni iznosa kredita, a `response_style` zabranjuje navođenje brojki. Prije toga LLM je izmišljao raspone kamata.
- **Po jedan novi primjer** u `loan_info` („How much could I borrow?”) i `account_balance` („What is the balance of my savings account?”). Oba ispravljaju pogrešno usmjeravanje koje su otkrili testovi.

### Izračun naknade (`actions/transfer_fee.py`)

Izračun naknade izdvojila sam u Python akciju jer LLM nije pouzdano primjenjivao minimalnu naknadu: za 1.000 EUR računao je „0,5 % = 5 EUR”, iako je minimum 10 EUR. Akcija:

1. provjeri je li iznos u drugoj valuti, s oznakom iza ili ispred iznosa („1,000 USD”, „USD 1,000”, „GBP 300”, „$500”, „£300”). Naknade su definirane u eurima, a akcija nema tečaj, pa ništa ne preračunava: korisnik dobije fiksni odgovor s pravilom za međunarodnu naknadu i molbu da navede iznos u eurima;
2. provjeri pita li korisnik je li plaćanje SEPA („Is a transfer of 1,000 EUR to the USA a SEPA payment?”, „How do I know if a transfer is SEPA?”, „Does a transfer to the USA count as SEPA?”, „Would this payment qualify as SEPA?”, „Does this transfer qualify for SEPA?”, „Is this a SEPA transfer of 1,000 EUR?”, „Is this transfer of 1,000 EUR SEPA?”, „Is Serbia part of SEPA?”). Tada se vrsta ne pretpostavlja: korisnik, s iznosom ili bez njega, dobije fiksni odgovor s definicijom SEPA i međunarodnog plaćanja iz dokumenta, oba pravila i pitanje. Sam upitni oblik nije dovoljan: „Can you tell me the fee for a SEPA transfer of 1,000 EUR?”, „Is there a fee for a SEPA transfer of 1,000 EUR?” i „Is a SEPA transfer of 1,000 EUR free?” izričiti su zahtjevi za SEPA naknadu;
3. inače pronađe iznos u eurima (bez iznosa ne dodaje ništa);
4. odredi vrstu plaćanja, ali samo iz izričitih riječi:
   - „non-SEPA”, „SWIFT”, „outside the SEPA area” ili valuta koja nije euro → međunarodna naknada: 0,5 % iznosa, najmanje 10 EUR, najviše 50 EUR;
   - „SEPA” ili „instant payment” → samo SEPA naknade: 0,00 EUR u mobilnom i internetskom bankarstvu, 1,50 EUR u poslovnici;
   - obje vrste u istoj poruci (npr. „SEPA … in HUF”, „compare SEPA and SWIFT”) ili nijedna → nema izračuna, nego fiksni odgovor s oba pravila i pitanjem koju vrstu korisnik misli;
5. za izričitu vrstu preda točan rezultat LLM-u kao `llm_context`. U svim ostalim slučajevima odgovor je fiksan (`assistant_message_override`), pa LLM nema što računati.

Država sama ne određuje vrstu plaćanja, jer su mnoge strane zemlje u SEPA području. Zato „send 1,000 EUR to Serbia” dobiva pitanje, a ne izračun. Vrijednosti pravila su u `routes.yaml`, a test provjerava da se slažu s dokumentom.

Ograničenja: popis valuta je ograničen na česte kodove i nazive (USD, GBP, CHF, HUF, RSD, BAM, PLN…). Kodovi TRY i RON namjerno nisu na popisu jer su to i obične riječi. Ispred iznosa prepoznaju se samo kodovi, ne nazivi valuta; kod ispred broja računa se kao valuta i kad je mišljen drukčije (npr. „bam 2”), ali tada korisnik dobije samo fiksni odgovor bez naknade. Pitanje o SEPA-i prepoznaje se u pet oblika: „count as / qualify as / qualify for SEPA”, „… is (a) SEPA (payment)?”, „Is … a SEPA payment?”, „Is this/that/my/the … SEPA (of 1,000 EUR)?” i „Is/Does … in / part of SEPA?”. Drukčije sročeno pitanje koje spominje SEPA smatra se izričitim SEPA zahtjevom. Pitanje oblika „Is this … SEPA?” ili „Is this a SEPA transfer of 1,000 EUR?” uvijek se smatra pitanjem o SEPA-i, pa korisnik koji je time htio pitati za naknadu dobije fiksni odgovor s oba pravila umjesto izračuna; to je oprezniji ishod.

## Zadatak 2: nagradna igra „Najbrži prst”

Ruta `najbrzi_prst` (tip rag, dokument s pravilima) ima akciju `actions/contest_entry.py`. Akcija svaki odgovor vraća kao fiksni tekst (`assistant_message_override`), tako da LLM ne može izmisliti rezultat ni proturječiti pravilima. LLM i dokument koriste se samo ako se akcija uopće ne izvrši (npr. prekorači limit od 5 s); tada `response_style` traži da kaže kako se prijava trenutačno ne može provjeriti.

### Kada je poruka prijava

Pravila (čl. 5) traže da korisnik jasno izrazi želju za prijavom. Router to ne razlikuje dovoljno dobro: „How do I take part in the prize game?” ima sličnost 0,911 s primjerom „I want to enter the prize game”. Zato odluku donosi akcija:

- prijava je samo jasan zahtjev, npr. „I want to enter…”, „sign me up”, „count me in”, „prijavi me”;
- zahtjev mora biti za nagradnu igru: poruka mora spominjati igru („prize game”, „contest”, „giveaway”, „draw”, „Najbrži prst”, „nagradna igra”…) ili biti sam zahtjev bez ičega drugog („Sign me up”, „Count me in”, „Can you sign me up?”). Zato „Sign me up for the newsletter” i „Add me to the mailing list” nisu prijava iako ih router šalje na ovu rutu;
- poruka s negacijom nije prijava. Prepoznaju se „not”, „no”, „never”, „cannot”, „do not”, skraćenice s „n't” (don't, didn't, won't, wouldn't, can't…, s ravnim ili tipografskim apostrofom i bez njega) te „ne”, „ne želim”, „nemoj”. Pravilo je grubo: negacija bilo gdje u poruci poništava prijavu, pa i „No problem, sign me up for the prize game” nije prijava;
- poruka s upitnom riječi ili objašnjenjem („what”, „how”, „if”, „explain”, „mean”, „kako”, „ako”…) nije prijava;
- tekst u navodnicima (dvostrukim, jednostrukim ili tipografskim) se zanemaruje, pa „I saw 'sign me up' on the screen” nije prijava. Jednostruki navodnik računa se samo na rubu riječi, tako da skraćenice kao „I'd” i „don't” i dalje rade.

Pravilo je namjerno oprezno. Posljedica je da ni „Sign me up if possible.” nije prijava; takav korisnik dobije pravila s uputom kako se prijaviti. Smatrala sam da je bolje jednom više pitati nego nekoga prijaviti bez jasnog pristanka.

Što se događa s pojedinom porukom:

- **pitanje ili negacija** → fiksni sažetak pravila (samo poznati korisnici, jednom, šest nagrada redom, besplatno, kako se prijaviti); poznati korisnik uz to vidi svoj status, koji se samo čita (`HMGET`), pa se ništa ne zapisuje i ne vide se tuđi rezultati;
- **anonimni korisnik** → odbijen, ništa se ne zapisuje;
- **prijava poznatog korisnika** → jedna Lua skripta koju Redis izvršava atomarno: provjera „je li već prijavljen”, redni broj, nagrada i zapis su jedan nedjeljiv korak.

### Zapis u Redisu

| Ključ | Tip | Sadržaj |
|---|---|---|
| `contest:<contest_id>:entries` | LIST | svaka valjana prijava redom bilježenja, kao JSON: `entry_number`, `prize`, `user_id`, `username`, `conversation_id`, `recorded_at_ms` (Redisov sat); to je evidencija iz čl. 7 |
| `contest:<contest_id>:participants` | HASH | pseudonim korisnika → njegov zapis; koristi se za „samo jednom” i za status |

- Nagrada je `prizes[redni_broj − 1]` iz `routes.yaml` (auto, laptop, mobitel, tri privjeska). Prijava nakon šeste se evidentira, ali bez nagrade.
- Pseudonim je prvih 16 znakova SHA-256 sažetka od `contest_id` i identiteta. ID i korisničko ime nisu u imenima ključeva ni u porukama chatbota (čl. 9); nalaze se samo u zapisu prijave, jer ih evidencija treba.
- API isti profil nalazi po ID-u ili po imenu i može mu kasnije dodati ID. Skripta zato provjerava i povezuje oba pseudonima, pa isti korisnik ne može dobiti dvije nagrade.
- Nova igra počinje novim `contest_id` u `routes.yaml`; stari zapisi ostaju radi revizije.

### Ishodi akcije

| `outcome` | Kada | Zapisano u Redis | `ok` |
|---|---|---|---|
| `info` | pitanje ili negacija | ne (status se samo čita) | `true`; `false` ako se status nije mogao pročitati |
| `rejected_anonymous` | anonimni korisnik | ne | `true` |
| `won` | prijave 1–6 | da | `true` |
| `pool_exhausted` | prijava nakon šeste | da, bez nagrade | `true` |
| `already_entered` | ponovna prijava; vraća izvorni rezultat | ne | `true` |
| `error` | Redis nije potvrdio rezultat | ne zna se (`recorded: null`) | `false` |

**Tehnička greška (čl. 8).** Ako Redis ne potvrdi rezultat, nema obećanja nagrade: poruka kaže da se prijava trenutačno ne može potvrditi i da korisnik pokuša ponovno. `recorded` je tada `null`, a ne `false`, jer istek veze može nastati i nakon što je Redis već izvršio skriptu. Ponovni pokušaj je siguran: ako zapis postoji, vrati se izvorni rezultat. Veza s Redisom ima istek od 2 s, pa akcija stigne vratiti vlastitu poruku prije limita od 5 s. Polje `error` sadrži samo tip greške, bez ključeva i podataka o korisniku.

### Rezultati kad igra završi

Vodič pita kako doći do prijava kad igra završi. Izvor istine je Redis, s identitetom i redom bilježenja:

```bash
docker compose exec redis redis-cli lrange contest:najbrzi_prst_2026:entries 0 -1
```

Drugi izvor je **History → Export Excel**: list `Messages`, stupac `action_result`, sadrži `outcome`, `entry_number`, `prize` i `recorded_at_ms`, a korisnik se vidi na listu `Conversations`. Provjerila sam da se iz exporta može složiti isti popis dobitnika kao iz Redisa.

Ograničenja koja treba znati:

- Excel export nije automatski oporavak Redisa.
- Redis i SQLite su odvojene baze bez zajedničke transakcije. Ako API padne nakon zapisa u Redis, a prije spremanja poruke, zapis postoji samo u Redisu.
- Redis u ovom `docker-compose.yml` sprema samo povremene snimke (`appendonly no`), pa pad odmah nakon prijava može izgubiti najnovije zapise. Za stvarnu igru trebalo bi uključiti `appendonly yes` (izvan `bot/`) i izvesti rezultate čim igra završi.

## Rezultati po razinama

Svi brojevi su iz stvarnih pokretanja 13. 12. 2026. Nakon zadnjeg pregleda ispravila sam prepoznavanje prijave (zahtjevi za nešto drugo, negacije sa skraćenicama), naknadu za iznose u drugoj valuti i pitanja o SEPA-i te dvije rečenice u `routes.yaml` (`standing_orders`, `card_limits`). Nakon toga sam ponovno pokrenula sve automatske provjere, uključujući puni `e2e_chat.py`. Zatim sam još jednom ispravila naknadu (pitanje o SEPA-i, oznaka valute ispred iznosa) i ponovno pokrenula testove naknade, routing, provjere kroz API i puni `e2e_chat.py`. Brojevi `e2e_chat.py` niže su iz tog pokretanja. Nakon toga sam još suzila prepoznavanje pitanja o SEPA-i („Is this a SEPA transfer…?”, „qualify for SEPA”); za tu izmjenu ponovno sam pokrenula testove naknade i nagradne igre te provjere kroz API, a puni `e2e_chat.py` nisam, jer nijedna njegova poruka nije promijenila vrstu plaćanja (provjereno usporedbom stare i nove verzije akcije).

### 1. Routing

| Skup | Sadržaj | Originalni `bot/` | Sada |
|---|---|---|---|
| `routing_cases.csv` (76) | 33 poruke o novim temama i nagradnoj igri (5 iz povijesti), 10 susjednih namjera, 23 ostale poruke iz povijesti, 6 poruka koje ne smiju na nagradnu igru, 4 nepovezane | 35 / 61 (bez slučajeva Zadatka 2) | **75 / 76** |
| `routing_cases_holdout.csv` (23) | napisan nakon podešavanja ruta | 7 / 23 | **21 / 23** pri prvom pokretanju, 22 / 23 nakon jednog ispravka |

Ova dva broja ponovno sam provjerila i nakon zadnjih izmjena: 75 / 76 i 22 / 23, s istim dvjema greškama.

Originalni bot nove teme nije samo slao na fallback, nego često i na pogrešnu rutu s visokom sličnošću, npr. „What interest rate do you pay on savings?” → `loan_info` (0,729) i „Can I raise the spending limit on my debit card?” → `card_blocking` (0,685).

Na neviđenom skupu jedina nova greška bila je regresija koju je uvela moja ruta: „How much is in my savings account right now?” → `savings_accounts`. Ispravila sam je primjerom u `account_balance`. Zato je 21/23 pošteniji broj od 22/23.

Dvije preostale greške postoje i u originalnoj konfiguraciji, pa ih nisam „popravljala” dodavanjem testnih rečenica u primjere:

- „Recommend a good pizza place in Zagreb” → `weather_lookup` (0,673);
- „What time is it?” → `weather_lookup` (0,579).

**Curenje testova** (`check_test_leakage.py`): nijedna poruka iz testova novih ruta, nagradne igre ni neviđenog skupa nije među primjerima ruta. Osam testnih poruka namjerno je jednako originalnim primjerima (5 susjednih slučajeva i 3 poruke iz povijesti, jer sintetička povijest koristi neke originalne primjere). One provjeravaju da nove rute ne preuzmu poruke postojećih ruta; generalizaciju ne mjere.

### 2. RAG izvor

`e2e_chat.py`, 5 pokretanja po poruci. U nazivnik ulaze samo poruke koje imaju očekivani dokument: 12 RAG poruka × 5 = 60.

**RAG izvor: 60 / 60.** Šest poruka na statičkim, handoff i fallback rutama (uključujući `card_blocking`) nema RAG izvor i nije u ovom nazivniku.

### 3. Točnost odgovora

`e2e_chat.py` uz svaki odgovor provjerava obavezne činjenice (npr. 10 EUR za izričito non-SEPA prijenos od 1.000 EUR, ATM limit 1.000 EUR) i zabranjene tvrdnje (npr. „5 EUR”, „I will block your card”, traženje podataka o kartici, bilo kakav postotak kamate za kredit). Provjere su jednostavni regularni izrazi, pa mogu propustiti grešku ili odbiti dobru rečenicu. Zato sam odgovore čitala i ručno.

Svaka poruka šalje se 5 puta jer LLM ne odgovara uvijek isto. Svaka razina ima svoj nazivnik, a bilo koja neuspjela provjera ili greška API-ja daje izlazni kod 1.

| Razina | Nazivnik | Rezultat |
|---|---|---|
| Routing | 18 poruka × 5 | **90 / 90** |
| RAG izvor | 12 poruka × 5 | **60 / 60** |
| Sadržaj | 18 poruka × 5 | **88 / 90**, izlazni kod 1 |

Oba pada su na istoj poruci: u 2 od 5 odgovora na „Can I raise the spending limit on my debit card?” nedostaje najviši iznos (10.000 EUR). Koraci i zadani iznos (3.000 EUR) bili su točni i nije bilo netočne brojke, ali je LLM izostavio činjenicu. Ta poruka pada i u ranijim punim pokretanjima: jednom je nedostajao najviši iznos (89 / 90), a jednom put u izborniku (89 / 90). Ni ruta `card_limits` ni njezin dokument nisu se mijenjali između zadnja dva pokretanja, pa razliku pripisujem nasumičnosti malog modela. To je poznato ograničenje, a ne greška u dokumentu, pa provjeru nisam ublažila. Nijedan od 15 odgovora `card_limits` nije spominjao blokadu kartice.

Popravci koje sam napravila nakon čitanja stvarnih odgovora:

| Problem | Ruta | Postojeća ili nova? | Popravak |
|---|---|---|---|
| „Instant plaćanja ne rade nedjeljom” | `payments_transfers` | nova | chunking je odvojio „24/7” od naslova; dokument sada uz svaku činjenicu imenuje vrstu plaćanja |
| „1.000 EUR → 5 EUR” | `payments_transfers` | nova | akcija `transfer_fee.py` |
| Maksimum za bankomat (5.000) pripisan plaćanjima; izmišljeni gumbi | `card_limits` | nova | jedna tablica zadanih i najviših iznosa, izraz „spending limit”, stvarni koraci |
| „I will block your card”, traženje znamenki kartice i broja telefona | `card_blocking` | postojeća | ruta je sada statička |
| Izmišljeni rasponi kamata („4–8 %”) | `loan_info` | postojeća | `loans.md` kaže da demo nema kamata; `response_style` zabranjuje brojke |

### 4. Poslovna logika

**`test_contest_entry.py`: 16 / 16** (ponovno pokrenuto nakon zadnjeg ispravka prepoznavanja prijave). Testovi rade protiv pravog Redisa, svaki s vlastitim privremenim `contest_id`. Pokrivaju:

- razlikovanje prijave od ostalih poruka: 13 prijava i 35 poruka koje nisu prijava (21 pitanje ili citat, 3 zahtjeva za nešto drugo poput newslettera, 11 negacija sa skraćenicama i bez njih);
- svih 35 poruka koje nisu prijava, poslanih od korisnika koji se još nije prijavio, ne mijenjaju Redis (cijelo stanje uspoređeno prije i poslije) i ne troše nagradu: sljedeća prava prijava dobije drugu nagradu;
- status je samo za čitanje i pokazuje samo vlastiti rezultat (cijelo stanje Redisa uspoređeno prije i poslije);
- anonimnog korisnika;
- šest nagrada redom pa iscrpljen fond, uz provjeru da svaki `ActionResult` odgovara zapisu u Redisu;
- ponovnu prijavu prije i nakon iscrpljenja fonda te ponovnu prijavu istog korisnika u novom razgovoru (vraća prvi rezultat i ništa ne zapisuje);
- korisnika samo s imenom i naknadno dodan ID;
- da identitet nije u imenima ključeva;
- 100 istovremenih korisnika → točno 6 dobitnika i redni brojevi bez ponavljanja;
- 30 istovremenih prijava istog korisnika → jedan zapis;
- nedostupan Redis: kod prijave `ok=false`, `outcome=error`, `recorded=None` i nema obećanja; kod upita za status `ok=false` i nema tvrdnje o rezultatu;
- pokretanje skripte kao zasebnog procesa.

Da bih provjerila da test hvata stvarni problem, privremeno sam napisala neatomarnu verziju („pročitaj duljinu, pa zapiši”). Sa 100 istovremenih korisnika ona je podijelila 38 automobila.

**`test_transfer_fee.py`: 16 / 16** (ponovno pokrenuto nakon zadnjeg ispravka). Pokriva prepoznavanje iznosa, minimum, postotak i maksimum (1.000 EUR → 10 EUR, 5.000 EUR → 25 EUR, 20.000 EUR → 50 EUR), vrstu plaćanja (izričito non-SEPA → 10 EUR za 1.000 EUR; izričito SEPA → samo SEPA naknade; nejasno, proturječno, „SEPA … in HUF” ili usporedba → bez izračuna; država sama ne odlučuje), pitanja je li plaćanje SEPA (bez pretpostavljene vrste i bez naknade, i kad nema iznosa), izričite SEPA zahtjeve u upitnom obliku („Can you tell me the fee for a SEPA transfer…?” → SEPA naknada), iznose u drugoj valuti s oznakom iza i ispred iznosa (bez preračunavanja, bez naknade i bez konteksta iz kojeg bi LLM mogao računati), riječi i iznose u eurima koji nisu strana valuta te slaganje `routes.yaml` s dokumentom. Testovi provjeravaju polja `ActionResult`, a ne samo vrstu plaćanja. Osam obaveznih slučajeva iz prvog pregleda, sedam SEPA slučajeva iz drugog i sedam iz trećeg provjeravaju se i zajedno. Nakon svakog ispravka novi testovi padaju s prethodnom verzijom akcije (12 / 15 nakon drugog, 14 / 16 nakon trećeg ispravka), dakle hvataju prijavljene greške.

**`e2e_contest.py` kroz pravi API: 17 / 17** (ponovno pokrenuto nakon zadnjeg ispravka, u zasebnom privremenom `contest_id`). Pokriva sve scenarije iz vodiča: anonimni korisnik, prvi korisnik osvaja automobil, ponovna prijava u istom i u novom razgovoru, korisnici 2–6 redom i sedmi nakon iscrpljenja fonda. Uz to pokriva pitanja, negaciju, status dobitnika i korisnika koji se nije prijavio te naknadno dodan ID. Nakon testa Redis je imao točno 7 zapisa, dakle pitanja i upiti za status nisu ništa zapisali.

Kroz API sam provjerila i pet poruka iz pregleda (tri pitanja sa „sign me up” i dvije proturječne vrste plaćanja): 5 / 5, broj prijava ostao je 0 i nijedan odgovor nije dao jednu naknadu.

Nakon dodavanja jednostrukih navodnika kroz API sam poslala još četiri poruke: dvije s citatom „'sign me up'” dobile su pravila, a broj zapisa u Redisu ostao je isti (7 prije i poslije); „I'd like to enter the prize game” i „Sign me up” zabilježene su kao prijave (4 / 4).

Nakon zadnjeg ispravka kroz API sam poslala još 31 provjeru (u istom privremenom `contest_id`), 31 / 31:

- 15 poruka koje nisu prijava (newsletter, mailing lista, citati, sve negacije iz pregleda, „Sign me up if possible”, „What happens if I enter the prize game?”): sve su dobile pravila, a broj zapisa u Redisu ostao je 7;
- „Sign me up”, „I'd like to enter the prize game” i „I want to participate in the prize game” od tri nova korisnika zabilježene su kao prijave (fond je već bio iscrpljen, pa bez nagrade), a ponovni pokušaj u novom razgovoru vratio je „already entered”; točno 3 nova zapisa;
- osam obaveznih slučajeva naknade od anonimnog korisnika: SEPA 0.00 EUR, non-SEPA i „outside the SEPA area” 10.00 EUR, „1,000 USD” s molbom za iznos u eurima, a „SEPA … in HUF”, usporedba, pitanje o SAD-u i Srbija s fiksnim odgovorom; nijedan odgovor nije sadržavao „5 EUR”, „5.00 EUR” ni „5 USD”.

Nakon tih provjera u `contest_entry.py` premjestila sam jedan komentar (samo komentar, bez promjene koda) i ponovno pokrenula `test_contest_entry.py`: 16 / 16.

Nakon drugog ispravka naknade (pitanje o SEPA-i i oznaka valute ispred iznosa) kroz API sam poslala još 12 poruka, 12 / 12: tri izričita SEPA zahtjeva (i u obliku „Can you…”) dobila su 0.00 / 1.50 EUR, četiri pitanja je li plaćanje SEPA dobila su fiksni odgovor bez naknade, četiri iznosa s oznakom ispred („USD 1,000”, „USD 1,000.00”, „GBP 300”, „CHF 2,000”) dobila su molbu za iznos u eurima, a non-SEPA 1.000 EUR i dalje 10.00 EUR. Sve su poruke otišle na `payments_transfers`.

Nakon trećeg ispravka (pitanja „Is this a SEPA transfer of 1,000 EUR?”, „Does this transfer qualify for SEPA?”, „Is this transfer of 1,000 EUR SEPA?”) kroz API sam poslala 14 poruka, 14 / 14: ta tri pitanja dobila su fiksni odgovor bez naknade i bez konteksta za LLM; „What is…”, „Can you tell me…” i „Can you calculate the fee for a SEPA transfer of 1,000 EUR?” dobila su 0.00 / 1.50 EUR; „How much does a SEPA transfer cost?” (bez iznosa) dobilo je 0.00 EUR iz dokumenta; non-SEPA 1.000 EUR i dalje 10.00 EUR; Srbija, „SEPA … in HUF”, usporedba, pitanje o SAD-u, „1,000 USD” i „USD 1,000” dobili su isti fiksni odgovor kao prije. U jednom odgovoru na „Can you calculate…” LLM je netočno napisao da kontekst akcije ne daje naknadu, ali iznosi su bili točni.

**Tehnička greška kroz API.** S pauziranim Redis containerom prijava je za 2,7 s vratila `ok=false`, `outcome=error` i poruku bez obećanja, upit za status vratio je pravila uz „I could not check your entry status right now”, a broj zapisa ostao je isti.

### 5. Regresija

- Sve 23 poruke iz povijesti i svih 10 susjednih namjera idu na očekivanu rutu.
- Postojeće rute u `e2e_chat.py` (`account_balance`, `agent_handoff`, fallback, `card_blocking`, `loan_info`) imaju točnu rutu u svim pokretanjima; sadržaj je prema tablici u dijelu 3.
- Ponovna obrada povijesti iz Zadatka 3 (`analysis/replay_router.py`): s originalnom konfiguracijom rezultat je identičan spremljenom, a s novom 23 od 28 poruka idu na istu rutu i 5 nekad nepodržanih tema na nove rute.

### Ručna provjera u pregledniku

Prije zadnjih ispravaka (newsletter i negacije u nagradnoj igri, iznos u drugoj valuti i pitanje o SEPA-i, dvije rečenice u `routes.yaml`) aplikaciju sam provjerila i ručno, kroz sučelje na `http://localhost:5173` u Chromeu. Zadnje ispravke provjerila sam automatskim testovima i porukama kroz API, ne ponovno u pregledniku. Plaćanja, limiti, štednja, trajni nalozi, blokada kartice i cijela nagradna igra ponašali su se kao u automatskim testovima. Pitanje o povećanju spending limita postavila sam 5 puta i svih 5 odgovora navodi najviši iznos od 10.000 EUR. Nagradnu igru sam pritom testirala u zasebnom, privremenom `contest_id`, da ne potrošim nagrade u pravoj igri.
