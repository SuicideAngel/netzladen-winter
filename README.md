# Netzladen Winter

<img src="custom_components/netzladen_winter/brand/icon.png" alt="Netzladen Winter" width="72" height="72" align="right">

Home-Assistant-Integration für die Netzladung eines Heimspeichers. Sie berechnet den Ziel-Ladestand aus Verbrauch, PV-Prognose und optionalem Wetter. Alle Einstellungen liegen in der Home-Assistant-Oberfläche.

## Getestete Anlagen und Prognosen

- Sungrow **SH10RT** mit **SBR160**
- Sungrow **SH6.0RT** mit **SBR096**
- **Solcast** mit Stundenwerten und **Forecast.Solar** mit Tageswerten

## Voraussetzungen

- **Home Assistant 2026.11 oder neuer.**
- **Speicher und Wechselrichter:** Home Assistant braucht den aktuellen, minimalen und maximalen Akkuladestand. Speicherkapazität und Backupreserve kannst du auch direkt eingeben. Für die aktive Steuerung braucht es zusätzlich schreibbare Regler und Rückmeldungen. Für Sungrow ist M. Kaisers Modbus-Anbindung ein Beispiel. [Sungrow-Anbindung von M. Kaiser](https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant)
- **Verbrauch:** Ein fortlaufender Hausverbrauchszähler oder die Zähler für PV, Netz und Batterie zur Berechnung des Verbrauchs. Wenn du Wärmepumpe oder Wallbox berücksichtigen willst, wähle die passenden Energiezähler.
- **PV-Prognose:** Eine vollständige Stundenprognose oder die für heute erwartete PV-Tagesmenge. [Solcast für Home Assistant](https://github.com/BJReplay/ha-solcast-solar) · [Forecast.Solar](https://www.home-assistant.io/integrations/forecast_solar/)
- **Optional:** Eine Wetterentität mit Stundenprognose und ein Außentemperatursensor. Einen Sensor für den aktuellen Arbeitspreis brauchst du nur beim dynamischen Tarif.

## Installation

Füge `SuicideAngel/netzladen-winter` im **Marketplace → Benutzerdefinierte Repositories** als Integration hinzu und installiere **Netzladen Winter**. Starte Home Assistant neu, wenn du dazu aufgefordert wirst, und öffne **Einstellungen → Geräte & Dienste → Integration hinzufügen**.

## Einrichtung

Bei der Ersteinrichtung mit einem einzelnen Sungrow-Wechselrichter und M. Kaisers Modbus-Anbindung werden erkannte Speicherentitäten, fortlaufende Energiezähler und bei aktiver Steuerung die passenden Regler vorausgewählt. Du kannst jeden Vorschlag ändern. Wähle die PV-Prognose und bei einem dynamischen Tarif den Preissensor selbst aus. Prüfe die Speicherkapazität, die Ladegrenzen und bei Bedarf die separaten Zähler für Wärmepumpe und Wallbox.

| Bereich | Was du einstellst |
| --- | --- |
| **Speicher** | Aktueller, minimaler und maximaler Ladestand, Kapazität und Backupreserve. Die Ladegrenzen für Speicher und Netz sind separat einstellbar. Beim Netzladen gilt der kleinere Wert. |
| **Verbrauch** | Fortlaufender Hauszähler oder Energiebilanz aus PV-, Netz- und Batteriezählern. Bei Bedarf Zähler für Wärmepumpe und Wallbox auswählen. Die Wallbox wird vom gemessenen Hausverbrauch abgezogen. |
| **Prognose** | Format und Sensor für die PV-Prognose. Bis genug Verbrauchswerte vorliegen, gilt die eingestellte Ersatzlast. |
| **Tarif** | Festes Fenster ab Mitternacht bis zum einstellbaren Ladeende oder dynamische Freigabe über einen aktuellen Preissensor. Beide Modi gelten in den ausgewählten Monaten. |

Im **festen Tarifzeitfenster** richtet sich das Ladeziel nach dem Bedarf ab Ladeende, zum Beispiel ab 05:00 Uhr. Vor Beginn der Zwangsladung und ab Erreichen des Ladeziels bleibt der Wechselrichter bei aktiver Steuerung im Haltemodus. Der Speicher entlädt in dieser Zeit nicht und das Haus bezieht fehlende Leistung aus dem Netz. Mit Ende des Tarifzeitfensters kehrt der Wechselrichter in den Eigenverbrauch zurück.

Im **dynamischen Modus** liefert der Preissensor den aktuellen Arbeitspreis. Eine günstige Phase beginnt unterhalb deiner Preisgrenze. Netzladen oder Halten darf bei genau der Grenze weiterlaufen. Mit einem Preisfahrplan berechnet die Integration das Speicherziel für das Ende der zusammenhängenden günstigen Phase. Ist im Fahrplan eine weitere günstige Phase bekannt, deckt das Ziel höchstens den Bedarf bis zu deren Beginn. Vor der Zwangsladung und ab Erreichen des Ladeziels hält der Wechselrichter den Speicher. Bei einem zu hohen Preis, einer ungültigen Preismeldung oder einer Lücke im verfügbaren Preisfahrplan kehrt er in den Eigenverbrauch zurück.

Der Preissensor kann die wiederkehrenden Tarifzeiten von **Octopus Energy Germany** (`timeslots`) oder dessen datierte Preisintervalle (`rates`) liefern. Andere Sensoren können datierte Intervalle im Attribut `price_periods` liefern. Jedes Intervall enthält `start` und `end` als ISO-Zeitpunkte mit Zeitzone sowie `price` in der Einheit des Sensors. Unterstützte Einheiten sind ct/kWh, EUR/kWh und EUR/MWh.

Bei einem Preissensor ohne Preisfahrplan gilt der aktuelle Arbeitspreis und das Speicherziel berücksichtigt den Bedarf ab dem Berechnungszeitpunkt. Der Haltemodus setzt dabei wie bisher bei 100 % ein. Endet eine bekannte günstige Phase erst am nächsten Tag, kann die Integration mit einem PV-Prognosesensor für morgen vorausplanen. Bei Tagesprognosen wählst du dafür die erwartete Erzeugung für morgen aus.

Unter **Prognose und Ladeplanung** wählst du **Stundenwerte** für Solcast oder einen kompatiblen Sensor mit `detailedHourly`. Für Forecast.Solar wählst du **Tagesmenge** und den Sensor **Geschätzte Energieerzeugung – heute**. In diesem Modus verteilt Netzladen Winter den Tageswert geschätzt zwischen Sonnenaufgang und Sonnenuntergang am hinterlegten Standort. Eine noch aus dem Vortag stammende Sensormeldung gilt als fehlende Prognose. Der optionale Sensor für morgen wird im Stundenmodus als Ersatz geprüft, wenn seine Stundenwerte nach einem Datumswechsel zum aktuellen Tag gehören.

Die Einstellung **Maximale Zeit ohne Preismeldung** zählt ab der letzten Meldung des Sensors an Home Assistant. Bleibt eine neue Meldung länger als die eingestellte Zeit aus, endet die Freigabe auch bei einem zuletzt günstigen Preis. Standard sind 90 Minuten. Eine neue Meldung mit demselben Preis setzt die Frist zurück.

## Lade- und Entladeleistung der Sungrow-SBR-Speicher

Die Leistungen in der Tabelle gelten auf der Batterieseite (DC). Sungrow gibt für Laden und Entladen dieselben Werte an. Die DC-Nennleistung und die maximale Leistung sind unterschiedliche Angaben. Die tatsächlich verfügbare Leistung hängt unter anderem von Batteriespannung, Temperatur und Wechselrichter ab. [Sungrow-Datenblatt](https://info-support.sungrowpower.com/application/pdf/2024/09/13/DS_20240907_SBR064_096_128_160_192_224_256_Datasheet_V5_EN.pdf#page=2) · [Sungrow-Batteriehandbuch, Tabellen 10-1 und 10-2](https://info-support.sungrowpower.com/application/pdf/2025/03/04/SBR064-256-UEN-Ver22-202502.pdf#page=64)

| Modell | Nutzbare Kapazität | DC-Nennleistung | Max. Ladeleistung | Max. Entladeleistung |
| --- | ---: | ---: | ---: | ---: |
| SBR064 | 6,4 kWh | 3,84 kW | 4,38 kW | 4,38 kW |
| SBR096 | 9,6 kWh | 5,76 kW | 6,57 kW | 6,57 kW |
| SBR128 | 12,8 kWh | 7,68 kW | 8,76 kW | 8,76 kW |
| SBR160 | 16,0 kWh | 9,60 kW | 10,95 kW | 10,95 kW |
| SBR192 | 19,2 kWh | 11,52 kW | 13,14 kW | 13,14 kW |
| SBR224 | 22,4 kWh | 13,44 kW | 15,33 kW | 15,33 kW |
| SBR256 | 25,6 kWh | 15,36 kW | 17,52 kW | 17,52 kW |

Für **SBR064 am SHRT-Wechselrichter** nennt Sungrow maximal **20 A** Lade- und Entladestrom. Das entspricht bei 128 V Nennspannung rund **2,56 kW**. Prüfe, ob dein konkretes Wechselrichtermodell für den SBR064 freigegeben ist. [Sungrow-Datenblatt, Fußnote 3](https://info-support.sungrowpower.com/application/pdf/2024/09/13/DS_20240907_SBR064_096_128_160_192_224_256_Datasheet_V5_EN.pdf#page=2)

Passe unter **Ladeleistung** die **maximale Ladeleistung des Speichers** und die **maximale Netzladeleistung** in **Watt** an deine Anlage an. Richte dich nach der kleineren zulässigen Grenze von Speicher und Wechselrichter. Beim Netzladen gilt der kleinere der beiden eingestellten Werte. Wenn du die Entladegrenze anpassen möchtest, stellst du sie am Wechselrichter oder in der Sungrow-Anbindung ein.

## Vorschau und Steuerung

Die **Vorschau** ist voreingestellt. Die Integration zeigt Ziel-Ladestand, konservative PV-Prognose und Betriebsstatus an.

Für die **aktive Steuerung** wählst du drei Regler für Ladegrenze, Zwangsladeleistung und maximalen SoC, zwei Auswahl-Entitäten für EMS-Modus und Ladebefehl sowie deren tatsächliche Rückmeldungen. Die Leistungsregler können W oder kW verwenden. Ohne gültige Speicherdaten und PV-Prognose startet keine Netzladung.

Die Integration wartet vor dem Start auf die Rückmeldung der eingestellten Reglerwerte. Nach dem Laden fordert sie Stopp und Eigenverbrauch an und prüft auch die zurückgesetzten Regler. Die wiederhergestellte Ladegrenze bleibt auf das eingestellte Speichermaximum begrenzt. Eine ausstehende Freigabe erscheint im Betriebsstatus und als Benachrichtigung. Bei einem Home-Assistant-Ausfall ist die Freigabe erst nach dem Wiederanlauf möglich.

Wenn eine andere Automation denselben Speicher steuert, kannst du sie als Sperre auswählen.

**Vor dem Entfernen:** Wechsle in den Vorschau-Modus und warte, bis die Integration den Wechselrichter freigegeben hat. Prüfe am Wechselrichter, dass er wieder im Eigenverbrauch läuft, die Zwangsladung aus ist und Ladegrenze sowie maximaler Ladestand wieder auf den vorgesehenen Werten stehen. Entferne die Integration erst danach.
