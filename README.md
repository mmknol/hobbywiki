# Hobbywiki: stappenplan (GitHub-versie, zonder NAS)

Je stuurt een bericht in een Telegram-groep. Elke paar minuten haalt GitHub Actions de nieuwe berichten op, zet ze op de wiki en publiceert de website. Je hebt geen NAS of server nodig, en alles is gratis.

```
Telegram-groep  →  GitHub Actions (elke ~5 min)  →  website (github.io)
```

Reken op ongeveer 20 minuten.

> **Let op:** draaide je al de NAS-versie met dezelfde bot? Stop die container dan. Twee bots met hetzelfde token zitten elkaar in de weg.

---

## Stap 1: Telegram-bot maken

1. Open in Telegram een chat met **@BotFather** (blauw vinkje).
2. Stuur `/newbot` en kies een naam en een gebruikersnaam die op `bot` eindigt.
3. Bewaar het **token** dat je krijgt (`7123456789:AAH...`).

## Stap 2: Repository maken en bestanden uploaden

1. Ga naar **github.com** en klik op **+ → New repository**.
   - Naam: `hobbywiki`
   - Kies **Public**. Dat is nodig voor een gratis website en gratis Actions.
   - Vink niets aan en klik op **Create repository**.
2. Klik op de pagina die verschijnt op **uploading an existing file**.
3. Pak de zip uit. Sleep de **inhoud** van de uitgepakte map (dus niet de map zelf) in het uploadvak. De mappen `.github`, `bot`, `docs` en `overrides` moeten mee.
4. Klik op **Commit changes**.

Zie je daarna geen map `.github` in je repository? Op een Mac verbergt Finder die map. Maak hem dan met de hand aan:
**Add file → Create new file**, typ als naam `.github/workflows/wiki.yml`, plak de inhoud van dat bestand en klik op **Commit changes**.

## Stap 3: Token als geheim opslaan

1. Ga in de repository naar **Settings → Secrets and variables → Actions**.
2. Kies het tabblad **Secrets** en klik op **New repository secret**.
   - Name: `TELEGRAM_TOKEN`
   - Secret: het token uit stap 1
3. Klik op **Add secret**.

## Stap 4: Website aanzetten

1. Ga naar **Settings → Pages**.
2. Kies bij *Build and deployment → Source* de optie **GitHub Actions**.
3. Ga naar het tabblad **Actions** → **Hobbywiki** → **Run workflow** → **Run workflow**.
   Na 1 à 2 minuten staat de site online op:
   `https://<jouw-gebruikersnaam>.github.io/hobbywiki/`

Zie je bij *Actions* een melding dat workflows uitstaan? Klik dan op **I understand… enable them**.

## Stap 5: Groep maken en toegang geven

1. Maak in Telegram een **groep** met je vader, je broer en de bot.
2. Maak de bot **beheerder** van de groep: Groepsinfo → Bewerken → Beheerders. Anders ziet de bot alleen berichten die met `/` beginnen.
3. Stuur in de groep: `/id`
4. Wacht maximaal een paar minuten. Sneller gaat het met **Actions → Hobbywiki → Run workflow**. De bot antwoordt dan met `ID van deze groep: -100…`.
5. Ga naar **Settings → Secrets and variables → Actions**, tabblad **Variables**, en klik op **New repository variable**:
   - Name: `TOEGESTANE_CHATS`
   - Value: het groep-ID, bv. `-100123456789`

Vanaf nu kan iedereen in die groep iets toevoegen. Wil iemand ook privé naar de bot sturen? Laat diegene `/id` naar de bot sturen en maak een variabele `TOEGESTANE_GEBRUIKERS` met dat ID. Meerdere ID's zet je achter elkaar, gescheiden door komma's.

Optioneel: met de variabele `STANDAARD_PAGINA` stel je in waar berichten zonder `#` heen gaan, als iemand nog geen pagina gekozen heeft. Standaard is dat "Algemeen".

## Stap 6: Testen

Stuur in de groep:
```
#modelbouw Eerste test!
```
Binnen ongeveer 5 à 15 minuten reageert de bot met een 👍 en staat het op de website. Wil je het meteen zien? Start het dan zelf via **Run workflow**.

---

## Spiekbriefje voor in de groep

Je kunt dit vastpinnen. `/help` in de groep laat het ook zien.

| Wat je stuurt | Wat er gebeurt |
|---|---|
| `#modelbouw Nieuwe lijm werkt goed` | Komt op de pagina **Modelbouw** (wordt zo nodig aangemaakt) |
| `Ook goed bij lage temperatuur` | Zonder # → op de pagina die jij het laatst gebruikte |
| Foto (bijschrift mag, bv. `#modelbouw Resultaat`) | Foto komt op de pagina |
| `.md`- of `.txt`-bestand met bijschrift `#documentatie/dg-1000-romp` | Nieuwe pagina: het bestand wordt de hele pagina, de `# kop` bovenaan wordt de titel. Bestaande pagina: het komt eronder, met de koppen één niveau omlaag |
| `#3d_printen` | Wisselen naar pagina **3d printen**, zonder iets toe te voegen |
| `/ongedaan` | Jouw laatste toevoeging weghalen |
| `/paginas` | Lijst van alle pagina's |
| `/link` | Adres van de wiki |

Tips:
- Lange, uitgewerkte teksten (meer dan 4096 tekens, met tabellen) stuur je het best als `.md`-bestand. Een geplakt bericht knipt Telegram anders in stukken. Andere bestanden, zoals een pdf, weigert de bot.
- Je kunt meerdere foto's tegelijk sturen, met `#onderwerp` in het bijschrift.
- Begin een regel met `## ` voor een tussenkopje, en gebruik `**vet**` of `- ` voor een opsomming.
- Grotere aanpassingen (tekst herschrijven, pagina verwijderen): open het bestand in `docs/` op github.com en klik op het potloodje. De site wordt daarna vanzelf opnieuw gebouwd.
- De naam van de site pas je aan in `mkdocs.yml` (`site_name`).

## Goed om te weten

- **Vertraging:** GitHub draait de bot ongeveer elke 5 minuten, en bij drukte soms later. Telegram bewaart berichten 24 uur, dus er gaat niets verloren.
- **60 dagen stilte:** komt er 60 dagen niets nieuws in de repository, dan zet GitHub de geplande taak stil. Je krijgt vooraf een mail. Zet hem weer aan via **Actions → Hobbywiki → Enable workflow**.
- **Openbaar:** iedereen met de link kan de wiki lezen, en de repository zelf ook. Zet er geen adressen, telefoonnummers of wachtwoorden op. Zoekmachines weren? Zet in `mkdocs.yml` `noindex: true`.
- **Telegram-ID's** worden onherkenbaar gemaakt opgeslagen in `bot/status.json`. Het token staat alleen in de geheime *Secrets*.
- **Bewerkte Telegram-berichten** worden niet bijgewerkt. Gebruik `/ongedaan` en stuur het opnieuw.
- **Geschiedenis:** elke toevoeging is een *commit*, dus er raakt nooit iets echt kwijt.

## Problemen oplossen

Kijk bij **Actions**: klik op de laatste (rode) run en dan op de stap die fout ging.

| Melding | Oplossing |
|---|---|
| `het secret TELEGRAM_TOKEN ontbreekt` | Stap 3 opnieuw doen. De naam moet exact `TELEGRAM_TOKEN` zijn |
| `Telegram weigert` | Token opnieuw kopiëren van @BotFather, zonder spaties |
| `Conflict: terminated by other getUpdates request` | De bot draait nog ergens anders, bv. op de NAS. Stop die |
| Bot reageert niet in de groep | Bot is geen beheerder, of `TOEGESTANE_CHATS` klopt niet |
| Website toont 404 | Settings → Pages → Source moet **GitHub Actions** zijn. Daarna **Run workflow** |
| Fout bij *Wijzigingen opslaan* (`permission denied`) | Settings → Actions → General → Workflow permissions → **Read and write permissions** |
