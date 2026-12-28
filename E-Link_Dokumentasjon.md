# Elektra E-Link

**Teknisk dokumentasjon og API-referanse · Bibliotekversjon 0.2.0 · Protokollversjon 1**

E-Link er et bibliotek for direkte kommunikasjon mellom programmer og mikrokontrollere på et lokalt IPv4-nettverk. Enheter finner hverandre med UDP-broadcast og sender applikasjonsmeldinger over TCP. Enhetene adresseres med en E-Link-ID i stedet for en fast IP-adresse.

E-Link er utviklet for Elektra-systemene, men er uavhengig av selve Elektra-programmene og E-Link-firmwaren.

## Innhold

1. [Oversikt](#1-oversikt)
2. [Nettverksoppsett](#2-nettverksoppsett)
3. [Python – installasjon og hurtigstart](#3-python--installasjon-og-hurtigstart)
4. [Python – API-referanse](#4-python--api-referanse)
5. [ESP32 – Arduino og PlatformIO](#5-esp32--arduino-og-platformio)
6. [C++ – API-referanse](#6-c--api-referanse)
7. [Desktop-C++](#7-desktop-c)
8. [Meldinger og integrasjon](#8-meldinger-og-integrasjon)
9. [Nettverksprotokoll](#9-nettverksprotokoll)
10. [Grenser, drift og sikkerhet](#10-grenser-drift-og-sikkerhet)
11. [Feilsøking](#11-feilsøking)
12. [Utvikling, bygging og distribusjon](#12-utvikling-bygging-og-distribusjon)

---

## 1. Oversikt

### 1.1 Hva biblioteket gjør

- Oppdager andre E-Link-enheter på samme lokale nettverk.
- Oppretter direkte TCP-forbindelser til ønskede E-Link-ID-er.
- Godtar innkommende forbindelser.
- Sender og mottar JSON-objekter i begge retninger.
- Overvåker forbindelser med TCP-heartbeat (ping/pong).
- Forsøker automatisk gjenoppkobling til ønskede enheter når de blir oppdaget på nytt.
- Håndterer buffere, TCP-fragmentering og begrensede meldingskøer.

Biblioteket er **ikke** en sentral server eller en meldingsbroker. Det inneholder ikke kommandoer for lyd, lys, GPIO eller andre applikasjonsspesifikke handlinger. Disse defineres av programmene og firmwaren som bruker biblioteket.

### 1.2 Arkitektur

```mermaid
flowchart LR
    PY["Python-program"] --> WRAP["Python API: elink"]
    WRAP --> BIND["Native CPython-binding"]
    CPP["Desktop-C++"] --> ADAPTER["DesktopELink: lås + worker"]
    BIND --> ADAPTER
    ADAPTER --> CORE["Felles C++17-kjerne: elink::ELink"]
    ESP["ESP32-firmware"] --> CORE
    CORE --> SOCKET["Socket-abstraksjon"]
    SOCKET --> UDP["UDP – discovery"]
    SOCKET --> TCP["TCP – handshake, heartbeat, JSON"]
```

Det er én felles nettverks- og protokollimplementasjon. Python bruker en kompilert C++-binding; ESP32 bruker kjernen direkte. Desktop-adapteren håndterer nettverksarbeidet i en bakgrunnstråd. På ESP32 må firmware kalle `poll()` regelmessig.

| Plattform | Grensesnitt | Nettverksarbeid |
|---|---|---|
| Python (CPython) | `from elink import ELink` | Automatisk native bakgrunnstråd |
| Desktop-C++ | `elink::DesktopELink` | Automatisk bakgrunnstråd |
| ESP32 / Arduino | `elink::ELink` | Applikasjonen kaller `poll()` |
| Egen C++-applikasjon | `elink::ELink` | Applikasjonen kaller `poll()` |

Den lokale kopien av versjon 0.2.0 har C++17 som krav. Arduino/PlatformIO-konfigurasjonen er satt opp for klassisk ESP32 (`esp32dev`). Andre varianter og plattformer er ikke automatisk verifisert.

## 2. Nettverksoppsett

### 2.1 ID-er og porter

| Innstilling | Betydning | Standard |
|---|---|---|
| E-Link-ID | Logisk navn på en enhet | Må velges |
| Search port | UDP-porten brukt til å finne andre enheter | 15001 |
| Connect port | Lokal TCP-port for innkommende forbindelser | 15000 |
| Broadcast IP | IPv4-adressen discovery sendes til | 255.255.255.255 |

**Alle enheter som skal finne hverandre, må bruke samme search port.** Connect port kan være forskjellig mellom enhetene, fordi hver enhet annonserer sin egen TCP-port.

Eksempel på oppsett:

| Enhet | E-Link-ID | Search port (UDP) | Connect port (TCP) | Ønskede ID-er |
|---|---|---:|---:|---|
| Elektra-server | ECS | 15001 | 15000 | Ingen nødvendig |
| ESP32-knapp | KNAPP-01 | 15001 | 15000 | ECS, LYS-01 |
| ESP32-lys | LYS-01 | 15001 | 15000 | Ingen nødvendig |
| PC-klient | PC-01 | 15001 | 15002 | ECS |

Samme TCP-port kan brukes på forskjellige enheter med forskjellige IP-adresser. Flere E-Link-instanser på samme PC må normalt ha forskjellige lokale TCP-porter. Felles UDP-port kan brukes av flere instanser, men broadcast-distribusjon på samme PC varierer med operativsystemet.

ID-er er store/små-bokstav-sensitive, må være unike og kan ikke endres via API-et etter konstruksjon. Bruk helst korte, enkle ID-er. Kjernen støtter gyldig UTF-8, opptil 128 tegn (og 512 UTF-8-byte), og avviser tomme ID-er og NUL-tegn.

Hvis to fysiske enheter har samme ID, kan ikke E-Link skille dem pålitelig ved hjelp av ID-en. Kjernen forkaster en ny forbindelse med samme aktive ID fra en annen IP-adresse; det er ingen automatisk, stabil tildeling av nye ID-er.

### 2.2 Hvem skal velge hvem?

Forbindelsen er toveis. Det holder at **én** av partene legger til den andre som ønsket forbindelse.

```mermaid
sequenceDiagram
    participant A as KNAPP-01
    participant B as ECS
    Note over A: add_connection("ECS")
    B-->>A: UDP discovery: ECS, TCP-port
    A->>B: TCP connect
    A->>B: Handshake: KNAPP-01
    B->>A: Handshake: ECS
    A->>B: JSON-melding
    B->>A: JSON-svar
    A->>B: Ping
    B->>A: Pong
    B->>A: Ping
    A->>B: Pong
```

`add_connection()` starter ikke en synkron tilkobling. Den registrerer ID-en som ønsket. Ved neste passende discovery-pakke prøver kjernen å etablere TCP. `is_connected()` blir først sann etter fullført handshake.

ECS kan dermed godta forbindelser fra enheter som ikke er konfigurert på forhånd. Om ECS også ønsker å gjenopprette forbindelsen på eget initiativ, kan ECS registrere den andre enheten med `add_connection()`.

### 2.3 Flere mål og gjenoppkobling

Hver instans kan ønske flere ID-er samtidig. E-Link etablerer separate TCP-forbindelser og kan kommunisere direkte mellom ESP32-enheter, uten at en PC må være aktiv.

Ved nettverksbrudd fjernes den ødelagte TCP-forbindelsen. Ønskede ID-er beholdes, og en senere discovery-pakke kan utløse et nytt forsøk. `stop()` og deretter `start()` beholder også ønskelisten.

Det kreves ikke en vedlikeholdt offentlig liste over alle enheter på LAN-et. API-et eksponerer kun ønskede ID-er og aktive, ferdig handshakede forbindelser, ikke en komplett liste over alle observerte broadcast-avsendere.

## 3. Python – installasjon og hurtigstart

Pakken heter **elektra-elink** og importen heter **elink**. Versjon 0.2.0 er en native CPython-utvidelse, ikke en ren Python-fil.

### 3.1 Installer wheel på Windows

Åpne PowerShell i riktig prosjekt/venv og sjekk Python-versjonen:

```powershell
python --version
python -m pip --version
```

Last ned en wheel som passer til Python-versjon, operativsystem og CPU-arkitektur fra GitHub Actions. En typisk Windows-wheel for CPython 3.12 på x64 heter:

```powershell
python -m pip install .\elektra_elink-0.2.0-cp312-cp312-win_amd64.whl
```

Hvis pakken er bygget på nytt uten endret versjon:

```powershell
python -m pip install --force-reinstall .\elektra_elink-0.2.0-cp312-cp312-win_amd64.whl
```

Dette er et eksempel på et filnavn. Bruk navnet på den faktiske wheel-filen. En `cp312`-wheel er ikke en generell wheel for alle Python-versjoner.

### 3.2 Installer fra kildekode

Kjør i bibliotekets rotmappe (der `pyproject.toml` ligger):

```powershell
python -m pip install .
```

For utvikling:

```powershell
python -m pip install -e .
```

Bygg fra kildekode krever C++17-kompilator og passende Python-utviklingsverktøy. På Windows brukes Microsoft Visual C++ Build Tools. Endringer i C++-kjernen eller bindingen må kompileres på nytt, også med editable install.

### 3.3 Verifiser installasjonen

```powershell
python -m pip show elektra-elink
python -c "import elink; print(elink.__file__)"
python -c "import elink._native; print(elink._native.__file__)"
```

Bruk den samme Python-tolkeren for installasjon og kjøring. En gammel `elink.py`-fil ved siden av programmet kan overskygge den installerte pakken.

### 3.4 Første forbindelse mellom to Python-programmer

**Mottaker – `server.py`**

```python
from elink import ELink

node = ELink("ECS", search_port=15001, connect_port=15000)

try:
    node.start()
    print(f"{node.elinkID} er startet")
    while node.running:
        message = node.receive(timeout=0.5)
        if message is not None:
            sender, data = message
            print(f"Fra {sender}: {data}")
            node.send(sender, {"status": "received"})
except KeyboardInterrupt:
    pass
finally:
    node.stop()
```

**Avsender – `client.py`**

```python
from time import sleep, monotonic
from elink import ELink

node = ELink("PC-01", search_port=15001, connect_port=15002)
node.add_connection("ECS")

try:
    node.start()
    deadline = monotonic() + 15

    while not node.is_connected("ECS") and node.running:
        if monotonic() >= deadline:
            raise TimeoutError("Fant ikke ECS")
        sleep(0.1)

    if not node.send("ECS", {"command": "ping"}):
        raise RuntimeError("Meldingen ble ikke lagt i sendekøen")

    response = node.receive(timeout=5)
    print("Svar:", response)
finally:
    node.stop()
```

Start mottakeren først. Kjør helst programmene på forskjellige PC-er for å teste faktisk UDP-broadcast på LAN. Samme search port må brukes begge steder. `{"command":"ping"}` er i dette eksempelet en applikasjonsmelding, ikke bibliotekets automatiske heartbeat-pakke.

Biblioteket inkluderer også en CLI-demo:

```powershell
# PC A
python -m elink ECS --search-port 15001

# PC B
python -m elink PC-01 ECS --search-port 15001 --connect-port 15002
```

CLI-demoen skriver forbindelser og mottatte meldinger til terminalen og sender periodiske meldinger til aktive motparter.

## 4. Python – API-referanse

### 4.1 Konstruktør

```python
ELink(
    elinkID: str,
    network_broadcast_ip: str = "255.255.255.255",
    connect_port: int = 15000,
    search_port: int = 15001,
    *,
    broadcast_interval: float = 5,
    heartbeat_interval: float = 5,
    heartbeat_timeout: float = 15,
    connect_timeout: float = 2,
    handshake_timeout: float = 5,
)
```

| Parameter | Standard | Beskrivelse |
|---|---|---|
| `elinkID` | Påkrevd | Unik ID for denne instansen |
| `network_broadcast_ip` | 255.255.255.255 | Gyldig IPv4-adresse for utgående discovery |
| `connect_port` | 15000 | TCP-lytteport, heltall 1–65535 |
| `search_port` | 15001 | Felles UDP-discovery-port, heltall 1–65535 |
| `broadcast_interval` | 5 s | Tid mellom discovery-pakker |
| `heartbeat_interval` | 5 s | Tid fra handshake eller siste matchende pong til ny ping |
| `heartbeat_timeout` | 15 s | Maks ventetid på matchende pong etter at ping er køet |
| `connect_timeout` | 2 s | Maks tid for en pågående TCP-tilkobling |
| `handshake_timeout` | 5 s | Maks tid for handshake etter opprettet TCP |

Alle tidsparametere i Python er i **sekunder**, kan være desimaltall og må være positive og endelige (maks 4 294 967 sekunder). Tidsverdier konverteres til hele millisekunder, minst ett millisekund. For konstruktøren kan ugyldig ID, port og tidsverdi gi `ValueError`, og ugyldig IPv4-adresse kan gi `OSError`. Kjernen validerer også ID og øvrig konfigurasjon ved oppstart.

### 4.2 Livssyklus

| Metode | Returverdi | Beskrivelse |
|---|---|---|
| `start()` | `bool` | Starter sockets og native worker. `True` ved vellykket start; `False` hvis allerede aktiv. Oppstartsfeil gir normalt `OSError`. |
| `stop()` | `None` | Stopper worker, lukker sockets og sletter aktive forbindelser og meldingskø. Ønskede ID-er beholdes. Kan kalles flere ganger. |
| `__enter__()` | `ELink` | Starter instansen og returnerer den. |
| `__exit__(...)` | `None` | Stopper instansen ved avslutning av `with`-blokken. |

```python
with ELink("PC-01") as node:
    print(node.running)
# Sockets og bakgrunnstråd er nå stoppet.
```

`start()` betyr at nettverksmotoren kjører, ikke at ønskede enheter er tilkoblet. `stop()` venter på at worker-tråden avsluttes. Ventende meldinger forkastes ved stopp.

### 4.3 Forbindelser

| Metode | Returverdi | Beskrivelse |
|---|---|---|
| `add_connection(elinkID)` | `None` | Registrerer ønsket ekstern ID, også før `start()`. Ugyldig ID eller egen ID gir `ValueError`. |
| `disconnect(elinkID)` | `bool` | Fjerner ønsket ID og lukker matchende aktive/pågående forbindelser. `True` hvis noe ble fjernet/lukket. |
| `is_connected(elinkID)` | `bool` | Om det finnes en aktiv, ferdig handshaket TCP-forbindelse til ID-en. |
| `get_connections()` | `list[str]` | Sortert kopi av aktive ID-er. |
| `get_wanted_connections()` | `list[str]` | Sortert kopi av registrerte ønskede ID-er. |

```python
node.add_connection("ECS")
node.add_connection("LYS-01")

print("Ønsket:", node.get_wanted_connections())
print("Aktive:", node.get_connections())

if node.is_connected("ECS"):
    print("ECS er tilkoblet")

node.disconnect("LYS-01")
```

Om motparten fortsatt ønsker forbindelsen, kan den koble til igjen. `disconnect()` er ikke en permanent blokkering av innkommende forbindelser. Det finnes ingen separat denylist eller peer-autentisering i denne versjonen.

### 4.4 Sende meldinger

```python
send(elinkID: str, message: dict) -> bool
```

| Argument | Betydning |
|---|---|
| `elinkID` | ID-en til en aktiv motpart |
| `message` | Python-dictionary som kan serialiseres til et gyldig JSON-objekt |

```python
ok = node.send("ECS", {
    "command": "play",
    "scene": "Fest",
    "start": True,
})
```

- `True`: Meldingen er akseptert i den lokale native sendekøen. Det er **ikke** en kvittering fra mottakeren.
- `False`: Ingen aktiv forbindelse, full sendekø, ugyldig ramme eller størrelsesgrense.
- `TypeError`: Meldingen er ikke en `dict`, eller inneholder en verdi som Python ikke kan serialisere til JSON.
- `ValueError`: Eksempelvis ikke-endelige JSON-tall (`NaN`, `Infinity`).

Ingen automatisk kø for frakoblede enheter, gjenutsending etter brudd eller applikasjonskvittering er innebygd.

### 4.5 Motta meldinger

```python
receive(timeout: float | None = None) -> tuple[str, dict] | None
```

| Timeout | Betydning |
|---|---|
| `None` | Vent til en melding kommer eller instansen stopper |
| `0` | Returner umiddelbart hvis køen er tom |
| Positivt tall | Vent maksimalt dette antallet sekunder, i henhold til polling og systemets planlegging |

Returnerer `(sender, data)` for eldste melding i køen, eller `None` ved timeout/stopp. En mottatt tom dictionary er en gyldig melding. Bruk `is not None` for å teste resultatet.

```python
received = node.receive(timeout=0.1)
if received is not None:
    sender, data = received
    print(sender, data)
```

Mottak fjerner meldingen fra køen. Hvis flere deler av applikasjonen trenger samme melding, bør én mottakertråd distribuere den internt.

### 4.6 Lesbare egenskaper

| Egenskap | Type | Betydning |
|---|---|---|
| `elinkID` | `str` | Lokal E-Link-ID |
| `running` | `bool` | Om nettverksmotoren kjører |
| `last_error` | `str` | Siste oppstartsfeil eller alvorlige worker-feil, ellers normalt tom streng |
| `dropped_messages` | `int` | Antall nye mottatte meldinger forkastet fordi mottakskøens grenser er nådd (nullstilles ved vellykket `start()`) |

`last_error` er ikke en komplett nettverkslogg og oppdateres ikke nødvendigvis ved vanlig frakobling eller hver mislykket `send()`.

## 5. ESP32 – Arduino og PlatformIO

### 5.1 Legg til biblioteket

I et eksisterende firmwareprosjekt, legg biblioteket til i `platformio.ini`:

```ini
[env:esp32]
platform = espressif32@6.10.0
board = esp32dev
framework = arduino
monitor_speed = 115200
build_unflags = -std=gnu++11
build_flags = -std=gnu++17

lib_deps =
    https://github.com/XxD4rkNoahtorious666xX/ELink-library.git
```

For en lokal utviklingskopi, erstatt GitHub-adressen med for eksempel `symlink://C:/Utvikling/ELink-library`. I bibliotekets opprinnelige `examples/esp32`-mappe peker `symlink://../..` på rotnivået. Den relative stien skal ikke ukritisk kopieres til andre prosjekter.

GitHub-avhengigheten krever at PlatformIO kan hente repositoryet. For forutsigbare bygg i distribusjon bør avhengigheten festes til en verifisert tag eller commit med `#<tag-eller-commit>`, i stedet for alltid å hente nyeste kildekode.

```cpp
#include <ELink.hpp>
```

Du skal ikke kopiere en separat protokollimplementasjon inn i firmwaren. Det er tilstrekkelig å bruke samme C++-bibliotek.

### 5.2 Minimalt komplett ESP32-program

Dette programmet venter på Wi-Fi, forsøker å starte E-Link, mottar JSON-meldinger og svarer avsenderen. Ved Wi-Fi-brudd stoppes nettverksmotoren, og etter gjenoppkobling startes den på nytt.

```cpp
#include <Arduino.h>
#include <WiFi.h>
#include <ELink.hpp>

// Erstatt lokalt. Ikke legg ekte Wi-Fi-passord på GitHub.
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

elink::Config makeConfig() {
    elink::Config cfg;
    cfg.id = "ESP32-01";
    cfg.search_port = 15001;   // Identisk hos alle motparter
    cfg.connect_port = 15000;  // Lokal TCP-port
    return cfg;
}

elink::ELink elinkNode(makeConfig());
unsigned long lastStartAttempt = 0;
unsigned long lastWifiAttempt = 0;

void setup() {
    Serial.begin(115200);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    // ESP32 skal automatisk forsøke å koble til ECS:
    elinkNode.add_connection("ECS");

    lastStartAttempt = millis() - 5000UL;
    lastWifiAttempt = millis();
}

void loop() {
    const unsigned long now = millis();

    if (WiFi.status() != WL_CONNECTED) {
        if (elinkNode.running()) {
            elinkNode.stop();
        }
        if (now - lastWifiAttempt >= 5000UL) {
            lastWifiAttempt = now;
            WiFi.reconnect();
        }
        delay(10);
        return;
    }

    if (!elinkNode.running()) {
        if (now - lastStartAttempt >= 5000UL) {
            lastStartAttempt = now;
            if (!elinkNode.start()) {
                Serial.println(elinkNode.last_error().c_str());
            } else {
                Serial.println("E-Link startet");
            }
        }
        delay(10);
        return;
    }

    elinkNode.poll();

    while (auto message = elinkNode.receive()) {
        Serial.printf("Fra %s: %s\n",
                      message->sender.c_str(),
                      message->json.c_str());

        bool queued = elinkNode.send(
            message->sender,
            R"({"status":"received"})"
        );
        if (!queued) {
            Serial.println("Svar kunne ikke koes");
        }
    }

    delay(5);
}
```

På PC-en kan du for eksempel starte en Python-instans med ID `ECS`, samme search port og en ledig lokal TCP-port. For demonstrasjon bør én side sende en forespørsel, mens den andre svarer; unngå å la begge besvare alle svarmeldinger automatisk, da de kan utløse en endeløs meldingssløyfe.

**Viktig:** Unngå å kalle et globalt E-Link-objekt for bare `link` i ESP32-prosjekter. Verktøykjeden har en systemfunksjon med samme navn. Bruk for eksempel `elinkNode`.

Bygg og last opp:

```powershell
pio run
pio run -t upload
pio device monitor
```

Programmet er en integrasjonsmal, ikke et komplett E-Link-firmware med konfigurasjonsside, captive portal eller GPIO-håndtering. De funksjonene ligger på applikasjonsnivå. ESP32-malen er gjennomgått mot C++-API-et, men den er ikke kompilert eller testet på fysisk ESP32 i denne dokumentasjonsjobben.

### 5.3 Polling og tråder

- Opprett/start E-Link etter at ESP32 har nettverkstilkobling.
- Kall `elinkNode.poll()` ofte, anbefalt omtrent hvert 5–20 ms.
- Unngå lange blokkerende løkker, `delay(5000)` og treg I/O i samme Arduino-loop.
- Selve C++-kjernen er beregnet for én eiertråd/task. Dersom flere FreeRTOS-tasks skal bruke den samme instansen, må alle kall synkroniseres med samme lås.
- På ESP32 brukes ikke `DesktopELink`-adapteren.

Hvis du har en GPIO-task separat fra nettverkstasken, kan du bruke en intern kø til nettverkstasken i stedet for å kalle E-Link fra flere tasks samtidig.

## 6. C++ – API-referanse

### 6.1 Konfigurasjon

```cpp
elink::Config cfg;
cfg.id = "LYS-01";
cfg.search_port = 15001;
cfg.connect_port = 15000;
cfg.broadcast_ms = 5000;
cfg.heartbeat_ms = 5000;
cfg.heartbeat_timeout_ms = 15000;
cfg.connect_timeout_ms = 2000;
cfg.handshake_timeout_ms = 5000;

elink::ELink elinkNode(cfg);
```

Tidsparametere i C++ er i **millisekunder**, i motsetning til Python.

| Felt i `elink::Config` | Type | Standard / krav |
|---|---|---|
| `id` | `std::string` | Påkrevd – unik E-Link-ID |
| `broadcast_ip` | `std::string` | 255.255.255.255 |
| `connect_port` | `uint16_t` | 15000, ikke null |
| `search_port` | `uint16_t` | 15001, ikke null |
| `broadcast_ms` | `uint32_t` | 5000, positiv |
| `heartbeat_ms` | `uint32_t` | 5000, positiv |
| `heartbeat_timeout_ms` | `uint32_t` | 15000, positiv |
| `connect_timeout_ms` | `uint32_t` | 2000, positiv |
| `handshake_timeout_ms` | `uint32_t` | 5000, positiv |
| `max_connections` | `size_t` | Plattformavhengig, positiv |
| `max_frame` | `size_t` | Plattformavhengig, 512–65536 byte |
| `max_messages` | `size_t` | Plattformavhengig, positiv |
| `max_receive_bytes` | `size_t` | Plattformavhengig, positiv |

Plattformspesifikke standardgrenser er beskrevet i [kapittel 10](#10-grenser-drift-og-sikkerhet). Konfigurasjonen kopieres/flyttes inn i instansen; endring av den opprinnelige `cfg` etter konstruksjon påvirker ikke instansen. Ingen setters for nettverkskonfigurasjon er tilgjengelige.

### 6.2 Offentlige metoder

Header: `ELink.hpp`. Namespace: `elink`.

| Signatur | Effekt |
|---|---|
| `explicit ELink(Config config)` | Oppretter instans med valgt konfigurasjon. Starter ikke nettverket. |
| `~ELink()` | Frigjør instansen og lukker sockets. |
| `bool start()` | Starter nettverksmotoren. False ved ugyldig konfigurasjon, socket-feil eller allerede aktiv instans. |
| `void stop()` | Stopper nettverket og tømmer aktive forbindelser/køer. |
| `void poll()` | Driver nettverksarbeidet. Har ingen effekt hvis instansen er stoppet. |
| `bool running() const` | Om motoren er startet. |
| `const std::string& last_error() const` | Siste oppstartsfeil. |
| `const std::string& id() const` | Lokal ID. |
| `bool add_connection(const std::string& id)` | Ønsk en forbindelse; false hvis ugyldig/egen ID, true ellers (også allerede ønsket). |
| `bool disconnect(const std::string& id)` | Fjern ønsket ID og lukk matchende forbindelser. |
| `bool is_connected(const std::string& id) const` | Aktiv, ferdig handshaket forbindelse. |
| `std::vector<std::string> get_connections() const` | Sortert kopi av aktive ID-er. |
| `std::vector<std::string> get_wanted_connections() const` | Sortert kopi av ønskede ID-er. |
| `bool send(const std::string& id, const std::string& json_object)` | Køer en gyldig JSON-objektstreng til aktiv motpart. |
| `std::optional<Message> receive()` | Hent/fjern eldste mottatte melding dersom tilgjengelig. Venter ikke. |
| `std::size_t dropped_messages() const` | Antall meldinger forkastet ved full mottakskø. |

Instanser kan ikke kopieres. Unngå å beholde referanser returnert fra `id()` eller `last_error()` etter at objektet er destruert; kopier strengen hvis den skal lagres.

### 6.3 Meldingstype og JSON

```cpp
struct Message {
    std::string sender;
    std::string json;
};
```

C++-API-et tar JSON som tekststrenger. I motsetning til Python trenger C++-applikasjonen selv å tolke den mottatte nyttelasten dersom felter skal leses.

```cpp
if (elinkNode.is_connected("ECS")) {
    bool queued = elinkNode.send(
        "ECS",
        R"({"command":"play","start":true})"
    );
}
```

```cpp
while (auto message = elinkNode.receive()) {
    // message->sender: ekstern E-Link-ID
    // message->json: JSON-objekt som tekst
}
```

Bruk JSON-objekt som rot, ikke array, tall eller streng alene. Send JSON på én linje; faktiske CR- og LF-tegn inne i nyttelasten avvises. En vanlig JSON-serializer håndterer escaping av linjeskift og andre spesialtegn.

## 7. Desktop-C++

På PC kan `DesktopELink` brukes i stedet for å kalle `poll()` manuelt. Adapteren beskytter kjernen med en mutex og kjører en egen worker som normalt poller hvert femte millisekund.

```cpp
#include "DesktopELink.hpp"
#include <chrono>
#include <iostream>
#include <thread>

int main() {
    elink::Config cfg;
    cfg.id = "DESKTOP-01";
    cfg.search_port = 15001;
    cfg.connect_port = 15002;

    elink::DesktopELink elinkNode(cfg);
    elinkNode.add_connection("ECS");

    if (!elinkNode.start()) {
        std::cerr << elinkNode.last_error() << '\n';
        return 1;
    }

    // Begrens demoen til 30 sekunder for kontrollert avslutning.
    auto end = std::chrono::steady_clock::now()
             + std::chrono::seconds(30);
    while (elinkNode.running() &&
           std::chrono::steady_clock::now() < end) {
        if (auto msg = elinkNode.receive()) {
            std::cout << msg->sender << ": " << msg->json << '\n';
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }

    elinkNode.stop();
    return 0;
}
```

Desktop-API-et har samme forbindelses- og meldingsmetoder som C++-kjernen, med disse forskjellene:

- Ingen offentlig `poll()` eller `id()`-metode.
- `last_error()` returnerer en `std::string`-kopi.
- `receive()` er fortsatt ikke-blokkerende, i motsetning til Python-innpakningens standard `receive()`.
- Adapterens metoder synkroniserer tilgang til nettverkskjernen; applikasjonen må fortsatt sikre egen delte tilstand.
- Oppstart kan også kaste et C++-unntak ved eksempelvis manglende ressurser til å opprette tråden.

I et CMake-prosjekt som inkluderer E-Link-kildekoden, kan du linke mot målet `elink_desktop`. Målet `elink_core` inneholder bare nettverkskjernen. Windows krever Winsock (`ws2_32`), som bibliotekets CMake-konfigurasjon allerede håndterer.

## 8. Meldinger og integrasjon

### 8.1 Biblioteket er innholdsuavhengig

En melding kan inneholde de JSON-feltene applikasjonen ønsker. Biblioteket vet ikke hva en lyskommando eller sangkommando betyr:

```json
{
  "command": "play",
  "song": "intro.mp3",
  "volume": 70,
  "start": true
}
```

Dette er et **forslag til applikasjonsformat**, ikke et innebygd E-Link-API eller en bekreftelse på at dagens ECS støtter disse feltnavnene. Formatet må stemme med mottakerprogrammets egen kommandotolk.

Eksempel på en momentan knapp:

```json
{"command":"button","input":"KNAPP-01","start":true}
```

```json
{"command":"button","input":"KNAPP-01","start":false}
```

Applikasjonen sender den første meldingen ved trykk og den andre ved slipp. Mottakeren må definere handlingen og håndtere eventuelt bortfall av slippmeldingen (for eksempel med egen timeout dersom det er viktig at en funksjon ikke blir stående på).

### 8.2 Send til flere enheter

E-Link har ikke en egen gruppekommando. Registrer hvert mål, og send separat:

```python
targets = ["ECS", "LYS-01"]

for target in targets:
    node.add_connection(target)

# Kall når en knapp trykkes, eller en annen hendelse oppstår:
for target in targets:
    if not node.send(target, {"command": "on"}):
        print(f"Kunne ikke køe melding til {target}")
```

Meldingene sendes uavhengig og er ikke garantert å ankomme samtidig. `get_connections()` kan brukes til å iterere over alle aktive forbindelser hvis det er ønskelig, men en eksplisitt målliste er bedre når bare bestemte enheter skal utføre en handling.

### 8.3 Applikasjonskvittering

Når mottak må bekreftes, definer et eget meldings-ID-felt. For eksempel:

```json
{"command":"set_scene","scene":"Fest","request_id":"req-42"}
```

Mottaker kan svare etter at operasjonen er utført:

```json
{"type":"ack","request_id":"req-42","ok":true}
```

Dette formatet er også et forslag. Biblioteket tolker ikke feltene automatisk. For sikker gjenutsending må applikasjonen selv implementere timeout og håndtering av duplikater, slik at en kommando ikke utføres flere ganger ved et tapt svar.

### 8.4 Integrasjon med GUI

I Python kjører nettverksmotoren allerede i en native bakgrunnstråd. Det er derfor ikke nødvendig å drive selve nettverket med en separat Python-tråd. Blokkerende `receive()` bør likevel ikke brukes direkte i en GUI-hendelse.

Bruk enten en ikke-blokkerende GUI-timer (`receive(timeout=0)`) eller en egen mottakertråd som overfører meldinger til GUI-tråden med eksempelvis Qt-signaler. Begrens hvor mange meldinger som behandles per timer-tick for at grensesnittet skal forbli responsivt. Oppdater aldri GUI-widgets direkte fra en fremmed tråd hvis GUI-rammeverket krever hovedtråden.

## 9. Nettverksprotokoll

Dette kapitlet beskriver den implementerte protokollversjonen **1**, ikke pakkeversjon 0.2.0. Vanlige API-brukere trenger ikke sette sammen disse rå meldingene selv.

### 9.1 Discovery – UDP

UDP brukes kun til å oppdage adresser. Discovery sendes som ett UTF-8-JSON-datagram:

```json
{"protocol":"ELink","version":1,"type":"discovery","id":"ESP32-01","port":15000}
```

| Felt | Type | Innhold |
|---|---|---|
| `protocol` | Streng | ELink |
| `version` | Heltall | 1 |
| `type` | Streng | discovery |
| `id` | Streng | Annonserende E-Link-ID |
| `port` | Heltall | Annonsert lokal TCP-lytteport (1–65535) |

Avsenderens IP-adresse leses fra UDP-socketens `recvfrom()`, ikke fra et felt i JSON. UDP-avsenderporten er ikke TCP-porten og brukes ikke som sådan.

Kjernen sender discovery ved første polling etter oppstart og deretter hvert broadcast-intervall. Den starter kun egen TCP-tilkobling til en ønsket ID som ikke allerede er aktiv eller har en pågående utgående tilkobling.

Et aktivt TCP-samband opprettholdes selv om UDP-discovery slutter å komme.

### 9.2 TCP – framing

TCP er en bytestrøm, så en nettverkspakke er ikke det samme som en E-Link-melding.

Alle TCP-rammer er UTF-8 JSON-objekter avsluttet med ett linjeskift (LF, byte `0x0A`). Eksempelkodene under viser JSON-objektet; LF må legges til ved manuell protokollimplementasjon.

Kjernen samler ufullstendige rammer i en buffer, håndterer flere rammer i samme lesing og validerer protokollnavn, versjon og meldingstype. Ugyldige/ukjente TCP-meldinger eller overskredet rammegrense kan lukke forbindelsen.

### 9.3 Handshake

Begge endepunkter sender sin ID etter at TCP er opprettet:

```json
{"protocol":"ELink","version":1,"type":"handshake","id":"ECS"}
```

En utgående forbindelse krever at motpartens handshake-ID samsvarer med ønsket ID. En innkommende forbindelse kan godtas uten at ID-en er på ønskelisten, så lenge den har gyldig ID, ikke bruker egen ID og øvrige kontroller tillater den.

Hvis begge enheter kobler til samtidig, foretrekker kjernen forbindelsen opprettet av den leksikografisk mindre ID-en ved oppløsning av duplikate forbindelser fra samme IP-adresse. Dette er duplikathåndtering, ikke en ledervalgprotokoll.

### 9.4 Applikasjonsmelding

```json
{"protocol":"ELink","version":1,"type":"message","data":{"command":"on"}}
```

`data` må være et gyldig JSON-objekt. Avsender-IDen kommer fra den etablerte TCP-forbindelsens handshake.

### 9.5 Heartbeat

```json
{"protocol":"ELink","version":1,"type":"ping","nonce":1}
```

```json
{"protocol":"ELink","version":1,"type":"pong","nonce":1}
```

Begge sider sender ping uavhengig av hverandre. Mottaker svarer automatisk med pong og samme nonce. En matchende pong planlegger neste ping. Vanlig applikasjons- eller UDP-trafikk erstatter ikke en gyldig pong.

Med standardverdier er intervallet 5 sekunder og timeout 15 sekunder. Et brudd som ikke allerede oppdages av socket-laget, kan derfor typisk ta opptil omtrent 20 sekunder å oppdage fra siste vellykkede heartbeat, forutsatt regelmessig polling. Socket-feil kan oppdages tidligere.

### 9.6 Tilkoblingsforløp

```mermaid
stateDiagram-v2
    [*] --> Ventende
    Ventende --> Kobler_til: Discovery av ønsket ID
    Kobler_til --> Handshake: TCP etablert
    Handshake --> Aktiv: Gyldig ID
    Kobler_til --> Ventende: Timeout / socket-feil
    Handshake --> Ventende: Timeout / ugyldig ID
    Aktiv --> Ventende: Brudd / heartbeat-timeout
    Aktiv --> [*]: Fjernet ønsket ID
```

Diagrammet viser en forenklet utgående forbindelse der ID-en fortsatt er ønsket ved feil. Innkommende forbindelser begynner med akseptert TCP og handshake.

## 10. Grenser, drift og sikkerhet

### 10.1 Standardgrenser

| Begrensning | Desktop / Python | ESP32 |
|---|---:|---:|
| `max_connections` | 64 | 4 |
| `max_frame` | 65 536 byte | 8 192 byte |
| `max_messages` | 1 000 | 32 |
| `max_receive_bytes` (nyttelast i mottakskø) | 4 194 304 byte | 24 576 byte |
| Maks sendebuffer per peer, inkl. LF | 131 584 byte | 16 896 byte |

`max_connections` teller både aktive forbindelser og pågående TCP/handshake-sockets. Den er ikke et garantert antall samtidige tilkoblede enheter på fysisk maskinvare.

Størrelsen på JSON-rammen omfatter også konvolutten for protokoll, versjon, type og data. Nyttelasten må derfor være mindre enn `max_frame`. Sendebuffergrensen beregnes som `max_frame * 2 + 512`. Mottakskøen har både en grense på antall meldinger og en samlet bytegrense; nye meldinger som ikke får plass forkastes, og `dropped_messages` økes. Buffergrenser er ikke et totalestimat for prosessens eller ESP32-ens RAM-bruk; socketbuffere, JSON-parser, applikasjon og andre strukturer bruker også minne.

C++ kan endre disse grensene i `Config`. Python-konstruktøren eksponerer dem ikke i versjon 0.2.0.

### 10.2 Sikkerhet og pålitelighet

- Protokollen har **ingen innebygd autentisering eller kryptering**.
- E-Link-ID er et navn i protokollen, ikke identitetsbevis.
- Innkommende forbindelser fra ukjente ID-er kan aksepteres. Opprett en applikasjonsspesifikk tillatelsesliste for kommandoer hvis det kreves, men ikke behandle den som kryptografisk autentisering.
- Bruk E-Link på et betrodd, avgrenset lokalnett. Ikke videresend UDP- eller TCP-porten til internett.
- Ikke send passord, token eller andre hemmeligheter i ukrypterte E-Link-meldinger.
- Ikke oppfatt TCP-heartbeat som bekreftelse på at mottakerens fysiske oppgave er utført.
- E-Link er ikke et sikkerhetskritisk styringssystem. Kritiske funksjoner må ha egne, uavhengige sikkerhetsmekanismer, lokal feiltilstand og nødvendige tidsgrenser.

Ved bruk over ulike subnett, VLAN, gjestenett, VPN eller Wi-Fi med klientisolasjon kan discovery være utilgjengelig selv om TCP-forbindelser ellers er mulige. Denne versjonens offentlige API har ikke en metode for å tvinge direkte tilkobling til en manuelt oppgitt motparts-IP.

## 11. Feilsøking

| Symptom | Vanlig årsak | Tiltak |
|---|---|---|
| `ModuleNotFoundError: No module named 'elink'` | Installert i annet Python-miljø | Bruk `python -m pip show elektra-elink`, installer i riktig miljø. |
| `ImportError` for `elink._native` | Manglende/feil native binding eller Python/arkitektur-mismatch | Bygg/last ned riktig wheel; kontroller om en lokal `elink.py` overskygger pakken. |
| Wheel er allerede installert | Samme pakkeversjon | Bruk `--force-reinstall` hvis du bevisst vil installere et nybygg med samme versjon. |
| `UDP bind failed`, WinError 10013 | Reservert port, tilgangsproblem eller port i konflikt | Kontroller porten og prøv en annen ledig search port på **alle** deltakere, eksempelvis 25001. |
| `TCP bind failed` | Lokal TCP-port allerede brukt eller utilgjengelig | Velg en ledig connect port for den lokale instansen; ikke endre de andre unødvendig. |
| Ingen enheter oppdages | Ulik search port, brannmur, feil subnett eller klientisolasjon | Kontroller ID, UDP-port, broadcast-IP og samme LAN; test på to separate maskiner. |
| Discovery virker, men ingen aktiv TCP | TCP-port blokkert, feil ID/handshake eller kapasitet nådd | Kontroller ønskeliste, TCP-lytteport, brannmur og aktive/pågående forbindelser. |
| `send()` gir false | Ikke tilkoblet, full sendekø, ugyldig eller for stor melding | Sjekk `is_connected()`, JSON-format og størrelse. Ikke anta leveranse. |
| Forbindelsen faller ut periodisk | Ubesvart heartbeat, nettverksbrudd, lang blokkering på ESP32 eller overbelastning | Sørg for hyppig polling, små meldinger og stabilt nett. |
| ESP32: `'elink::ELink link' redeclared as different kind of symbol` | Globalt variabelnavn kolliderer med systemfunksjonen `link()` | Endre objektets navn og alle medlemskall til f.eks. `elinkNode`. |
| ESP32: feil rundt `std::optional` eller `std::string_view` | C++17 ikke aktivert | Bruk C++17 og kontroller byggflaggene. |
| Meldinger blir borte ved stor trafikk | Mottakskø full eller forbindelsen brytes | Overvåk `dropped_messages`, behandle køen raskere og bruk egne kvitteringer der det trengs. |
| Python 3.9-build på ubuntu-latest feiler før kompilering | Python 3.9 mangler i runnerens tilgjengelige Python-versjoner (observert på Ubuntu 26.04) | Ekskluder denne matrisekombinasjonen hvis Linux 3.9 ikke kreves, eller velg en verifisert kompatibel runner. |

Ved tilgangsproblemer på Windows kan du undersøke de lokale portene med PowerShell:

```powershell
Get-NetUDPEndpoint -LocalPort 15001 -ErrorAction SilentlyContinue
Get-NetTCPConnection -LocalPort 15000 -ErrorAction SilentlyContinue
netsh interface ipv4 show excludedportrange protocol=udp
```

Test TCP fra en annen PC med den faktiske IP-adressen til motparten:

```powershell
Test-NetConnection -ComputerName 192.168.1.50 -Port 15000
```

IP-adressen over er et eksempel. En vellykket test bekrefter kun TCP-tilgjengelighet, ikke UDP-discovery eller E-Link-handshake. Behold brannmuren aktiv; tillat nødvendig trafikk for riktige programmer/porter på et betrodd nettverk, heller enn å deaktivere hele brannmuren.

## 12. Utvikling, bygging og distribusjon

### 12.1 Prosjektstruktur

```text
ELink-library/
├── src/
│   ├── ELink.hpp            # Felles offentlig C++-API
│   ├── ELink.cpp            # Discovery, TCP, handshake, heartbeat og køer
│   ├── Socket.hpp           # Plattformtilpasset socket-lag
│   └── Json.hpp             # Intern JSON-validering/parser
├── platforms/desktop/       # DesktopELink, tråd og mutex
├── bindings/python/         # CPython native binding
├── python/elink/            # Offentlig Python-wrapper og CLI-demo
├── tests/                   # C++- og Python-tester
├── examples/                # Valgfrie hjelpeprogrammer
├── .github/workflows/       # Automatisk bygging og testing
├── CMakeLists.txt           # Desktop-C++-bygg
├── pyproject.toml           # Python-metadata
├── setup.py                # Bygging av native Python-utvidelsen
├── MANIFEST.in              # Kildepakkeinnhold
├── library.json             # PlatformIO-metadata
└── library.properties      # Arduino-bibliotekmetadata
```

Bibliotekets funksjonalitet krever ikke example-programmene. Merk at den eksisterende `CMakeLists.txt` har et demo-target som refererer til `examples/desktop/main.cpp` og ESP32-jobben i `build.yml` bygger `examples/esp32`. Dersom examples fjernes, må disse byggereferansene også fjernes eller erstattes med et separat minimalt kompileringstestprosjekt under `tests/esp32`.

### 12.2 Kjør tester lokalt

Python – installer den aktuelle utgaven først:

```powershell
python -m pip install .
python -m unittest discover -s tests -v
```

C++:

```powershell
cmake -S . -B build
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

ESP32 – kjør fra et PlatformIO-prosjekt som bruker biblioteket:

```powershell
pio run
```

Et vellykket ESP32-bygg beviser at programmet kompilerer og lenkes, men ikke at discovery, heartbeat eller Wi-Fi-gjenoppkoblingen fungerer på fysisk maskinvare. Det må testes med de aktuelle ESP32-enhetene.

### 12.3 Bygg og distribuer Python-wheel

```powershell
python -m pip wheel --no-deps . --wheel-dir dist
```

Prosjektets metadata oppgir Python >= 3.8. Det betyr ikke at alle Python-versjoner og OS-kombinasjoner har ferdig testede binærpakker. GitHub Actions-oppsettet i kildekopien bygger for CPython 3.9–3.13 på Windows og Linux. Native wheels må passe til mottakerens Python-versjon, plattform og arkitektur. Linux-wheels fra en Ubuntu-runner er ikke automatisk manylinux-kompatible.

### 12.4 GitHub Actions og releases

GitHub Actions kan bygge og teste biblioteket ved push til main, pull request eller manuell kjøring. Det kreves ikke en release for å bygge eller laste ned artifacts. En release med ferdige wheels er nyttig når andre Elektra-programmer skal hente en spesifikk stabil versjon.

Siste gjennomgåtte CI-logg (28. desember 2026) viste vellykket desktop-C++-bygg og test på Windows, macOS og Linux, samt native Python-wheels på Windows 3.9–3.13 og Linux 3.10–3.13. Linux 3.9 feilet under oppsett av Python på runneren, og ESP32-eksempelet feilet på variabelnavnet `link`. Det er ikke gjennomført en ny GitHub Actions-kjøring for å bekrefte rettelsene. Dokumentasjonens ESP32-eksempel bruker derfor `elinkNode` som variabelnavn.

### 12.5 Oppdater biblioteket for andre programmer

Ved endring i den felles C++-kjernen:

1. Test kjernen og bygg relevante Python-wheels på nytt.
2. Bygg firmware som bruker biblioteket på nytt.
3. Installer eller distribuer de nye binærfilene til programmene og enhetene.
4. For stabile publiseringer: oppdater pakkeversjonen i `pyproject.toml`, `library.json`, `library.properties` og `CMakeLists.txt` konsistent.
5. Oppdater protokollversjon og kompatibilitetsstrategi bare hvis wire-format eller protokollregler faktisk endres.

En kildekode-push til bibliotekets repository oppdaterer ikke automatisk allerede installerte wheels, kompilerte desktop-programmer eller flashet ESP32-firmware.

---

### Om dokumentasjonen

Verifisering av dokumentasjonen: De sju kjørbare Python-kodeblokkene er syntakskontrollert, alle JSON-eksemplene er validert, desktop-C++-eksempelet i kapittel 7 ble kompilert og lenket, og alle seks integrasjonstester for Python bestod lokalt på Linux (28. desember 2026). ESP32-eksempelet er ikke bygget i denne runden.

Dokumentasjonen er basert på den tilgjengelige kildekopien av Elektra E-Link 0.2.0, særlig `src/ELink.hpp`, `src/ELink.cpp`, `python/elink/__init__.py`, `bindings/python/module.cpp`, `platforms/desktop/DesktopELink.hpp`, pakkemetadata og byggkonfigurasjon. Den er ikke en verifisering av eventuelle nyere endringer på GitHub. Applikasjonskommandoene i kapittel 8 er illustrative forslag, ikke del av bibliotekets offentlige protokoll.
