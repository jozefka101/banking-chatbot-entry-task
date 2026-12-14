# Rješenje zadatka

Ovo je pregled sva tri zadatka iz `CANDIDATE_GUIDE.md`. Detaljna obrazloženja i rezultati testova su u [`tests/README.md`](tests/README.md) (Zadaci 1 i 2) i [`analysis/README.md`](analysis/README.md) (Zadatak 3).

## Pregled

| Zadatak | Što sam napravila | Gdje |
|---|---|---|
| 1 — nove bankarske teme | četiri nove rute: `payments_transfers`, `card_limits`, `savings_accounts` (RAG) i `standing_orders` (static); tri nova dokumenta u `bot/corpus/`; akcija za izračun naknade | `bot/routes.yaml`, `bot/corpus/`, `bot/actions/transfer_fee.py` |
| 2 — nagradna igra „Najbrži prst” | ruta `najbrzi_prst` i akcija koja prijavu bilježi atomarno u Redisu | `bot/routes.yaml`, `bot/actions/contest_entry.py` |
| 3 — analiza povijesti razgovora | analiza 100 razgovora, tri grafa i preporuke | `analysis/` |

Bot sada ima 12 ruta: 5 RAG (`loan_info`, `payments_transfers`, `card_limits`, `savings_accounts`, `najbrzi_prst`), 3 statičke (`card_blocking`, `account_balance`, `standing_orders`), 3 LLM (`small_talk`, `redis_counter`, `weather_lookup`) i 1 handoff (`agent_handoff`).

Teme za Zadatak 1 odabrala sam prema analizi iz Zadatka 3: to su bankarske teme koje su u povijesti završavale na fallbacku.

## Važnije odluke

- **Izračun naknade je u akciji, a ne u LLM-u.** LLM je za 1.000 EUR računao „0,5 % = 5 EUR” i zanemarivao minimum od 10 EUR. Akcija računa naknadu samo kad poruka izričito kaže vrstu plaćanja (SEPA ili non-SEPA) i navodi iznos u eurima. Ako vrsta nije jasna, ako se spominju obje ili ako korisnik pita je li plaćanje SEPA, dobije fiksni odgovor s oba pravila i pitanje. Iznos u drugoj valuti („1,000 USD” ili „USD 1,000”) akcija ne preračunava jer nema tečaj; korisnik dobije pravilo i molbu da navede iznos u eurima.
- **Nagradna igra ne ovisi o LLM-u.** Odgovore vraća akcija kao fiksni tekst, a prijava, provjera „samo jednom” i dodjela nagrade izvršavaju se kao jedna Lua skripta u Redisu. Prijava se bilježi samo na jasan zahtjev za nagradnu igru; pitanja, negacije (i skraćenice poput „can't”, „won't”) i zahtjevi za nešto drugo („Sign me up for the newsletter”) dobiju pravila.
- **`card_blocking` je postala statička ruta.** RAG verzija je u testovima tvrdila da sama blokira karticu i tražila podatke o kartici. Za sigurnosno osjetljivu uputu fiksni tekst je pouzdaniji.
- **`loan_info` više ne izmišlja kamate.** Dopunila sam `corpus/loans.md` rečenicom da demo nema kamatnih stopa i zabranila brojke u `response_style`.

`card_blocking` i `loan_info` su postojeće rute. Njihove slabosti postojale su i prije mojih izmjena; otkrila sam ih testiranjem stvarnih odgovora.

Ostale izmjene postojećih ruta su male: welcome i fallback poruka spominju nove teme (fallback nudi agenta), a `loan_info` i `account_balance` dobile su po jedan primjer.

Nisam mijenjala `core/`, `api/`, `frontend/`, `bot/settings.yaml` (modeli i prag routinga), `docker-compose.yml`, `Dockerfile` ni `data/app.db`. Direktorij `tests/` sadrži samo alate za provjeru i nije dio aplikacije.

## Kako provjeriti

Nakon `docker compose up -d --build` (u Git Bashu prije toga `export MSYS_NO_PATHCONV=1`):

```bash
docker compose cp tests api:/tmp/tests
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/check_routing.py
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/test_contest_entry.py
docker compose exec -T -e PYTHONPATH=/app api uv run python /tmp/tests/test_transfer_fee.py
```

Ove provjere ne pišu u bazu ni u pravu nagradnu igru. Testovi kroz pravi API (`tests/e2e_chat.py`, `tests/e2e_contest.py`) pišu u bazu i Redis; kako ih pokrenuti i kako zatim vratiti stanje opisano je u [`tests/README.md`](tests/README.md#vraćanje-stanja-nakon-e2e-testova).

Analiza iz Zadatka 3 ponovno se generira s `python analysis/analyze.py` (upute u [`analysis/README.md`](analysis/README.md#ponovno-pokretanje-analize)).

## Rezultati ukratko

| Provjera | Rezultat |
|---|---|
| Routing, glavni skup | 75 / 76 |
| Routing, neviđeni skup | 21 / 23 pri prvom pokretanju, 22 / 23 nakon jednog ispravka |
| Kroz API, 18 poruka × 5: routing / RAG izvor / sadržaj | 90 / 90, 60 / 60, 88 / 90 |
| Nagradna igra: unit testovi / kroz API | 16 / 16, 17 / 17 |
| Izračun naknade: unit testovi | 16 / 16 |

Rezultati u tablici dolaze iz posljednjih dostupnih pokretanja pojedinih provjera. Puni `e2e_chat.py` zadnji je put pokrenut prije završne izmjene regexa za SEPA pitanja; nakon te izmjene ponovno su pokrenuti `test_transfer_fee.py`, `test_contest_entry.py` i ciljane API provjere. Detalji i nazivnici su u [`tests/README.md`](tests/README.md#rezultati-po-razinama) i `review/TEST_RESULTS.md`.

## Poznata ograničenja

Ograničenja platforme, izvan `bot/`, koja nisam mijenjala:

- Redis sprema samo povremene snimke (`appendonly no`), pa pad odmah nakon prijave može izgubiti najnovije zapise.
- Redis i SQLite nemaju zajedničku transakciju.
- Router svaku poruku ocjenjuje zasebno, bez konteksta razgovora.
- API vraća UTC vrijeme bez oznake vremenske zone, pa ga History prikazuje kao lokalno vrijeme (kod mene sat vremena ranije).

Preostali rizici mog rješenja:

- Mali model (`llama3.2:3b`) u RAG odgovorima ponekad izostavi činjenicu ili doda vlastitu rečenicu.
- Provjere sadržaja pokrivaju samo testne poruke.
- Prepoznavanje prijave je jednostavno pravilo s riječima. Namjerno je oprezno, pa i „Sign me up if possible.” dobije pravila umjesto prijave, kao i svaka poruka s negacijom bilo gdje u rečenici („No problem, sign me up for the prize game”).
- Prepoznavanje valute i pitanja o SEPA-i također je pravilo s riječima: pokriva česte valute i nekoliko oblika pitanja („Is … a SEPA payment?”, „Is this … SEPA?”, „Does … count as / qualify for SEPA?”, „… is SEPA?”), ne svaki mogući izraz. Drukčije sročeno pitanje koje spominje SEPA dobije SEPA naknadu.
- „Recommend a good pizza place in Zagreb” i „What time is it?” idu na demo rutu za vrijeme, kao i u originalnoj konfiguraciji.

## Napomena o okruženju

Originalni `Dockerfile` se u čistom buildu (prosinac 2026.) ne izgradi. Kopira samo `pyproject.toml` (`requires-python >= 3.13`), bez `.python-version`, pa `uv` odabere najnoviji Python (3.15), za koji `onnxruntime` 1.27.0 nema wheel.

Build prolazi i API radi na Pythonu 3.13 s ove dvije izmjene prije `uv sync`:

```dockerfile
ENV UV_PYTHON=3.13
COPY pyproject.toml uv.lock .python-version ./
```

Nisam provjerila je li dovoljna samo jedna od njih. Lokalno sam koristila kopiju Dockerfilea s tom izmjenom i `docker-compose.override.yml` koji je koristi. Te dvije datoteke nisu dio predaje jer su izvan `bot/`.

## Korištenje AI alata

Pri izradi sam koristila Claude kao pomoć pri implementaciji, pregledu koda, testova i dokumentacije. Prije predaje pregledala sam rješenje i provjerila rezultate testiranja.
