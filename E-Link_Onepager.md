# E-Link
**TCP-kommunikasjon med automatisk oppdagelse · Elektra · 0.3-serien**

E-Link er et kommunikasjonsbibliotek for programmer, PC-er og ESP32-enheter på et lokalt nettverk. Det lar enheter finne og kommunisere med hverandre ved hjelp av unike navn (E-Link-ID), uten at brukeren trenger å konfigurere IP-adresser.

## Hva gjør E-Link?

- Oppdager enheter automatisk med UDP-broadcast.
- Kobler E-Link-ID til IP-adresse og TCP-port.
- Oppretter toveis TCP-forbindelser og kobler til igjen ved brudd.
- Gir oversikt over aktive og ønskede forbindelser.
- Transporterer tekst, binærdata og filer. JSON er valgfritt.

E-Link har ingen sentral server. Biblioteket håndterer kommunikasjonen, mens programmet bestemmer innholdet og hva mottakeren skal gjøre med det.

```text
EKS Client ── TCP ── EKS-Server ── TCP ── ESP32
                  Automatisk oppdagelse via UDP
```

## Kom i gang

Installer en wheel fra [GitHub Releases](https://github.com/XxD4rkNoahtorious666xX/ELink-library/releases) som passer din Python-versjon og plattform:

```bash
python -m pip install "./elektra_elink-0.3.1-cp312-cp312-win_amd64.whl"
```

Eksempel for Windows, Python 3.12. Bytt ut filnavnet med din nedlastede wheel.

Start to enheter fra hver sin terminal:

```bash
python -m elink EKS-Server --search-port 25001
python -m elink EKS-Client EKS-Server --search-port 25001 --connect-port 15002
```

De finner hverandre automatisk og utveksler testtekst.

## Bruk i ditt eget Python-program

```python
from elink import ELink

node = ELink("Min-Enhet", search_port=25001, connect_port=15003)
node.add_connection("EKS-Server")

with node:
    while node.running:
        result = node.receive(timeout=1)
        if result is not None:
            sender, data = result
            print(sender, data)
            node.send(sender, b"OK")
```

Motparten kan for eksempel sende `node.send("Min-Enhet", b"START")`.
JSON kan sendes med `node.send_json("Min-Enhet", {"start": True})`.

## Typiske bruksområder

| Enhet | Eksempel |
|---|---|
| EKS Client | Sender kommandoer til EKS Server |
| ESP32 | Sender knappestatus, RFID eller sensorverdier |
| PC-programmer | Utveksler binærdata, konfigurasjon eller filer |

**Husk:** ID-er må være unike. Alle deltakere må bruke samme UDP-søkeport (her 25001, standard 15001). TCP-lytteporter må være ulike for flere instanser på samme PC. TCP er en kontinuerlig bytestrøm: programmet må definere meldingsgrenser og eventuelle kvitteringer. Bruk biblioteket på et betrodd lokalnett; det har ikke innebygd kryptering eller autentisering.

**Plattformer:** Python på PC · C++ · ESP32 (Arduino/PlatformIO). Se [brukermanualen](E-Link_Brukermanual.md) for installasjon, komplett API og praktiske eksempler.

[GitHub-repositorium](https://github.com/XxD4rkNoahtorious666xX/ELink-library) · Basert på E-Link 0.3.0
