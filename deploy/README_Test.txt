MPP-Auswertungstool – README (Testversion {VERSION})
=====================================================================

Inhalt
  1. Was ist in diesem Ordner?
  2. Voraussetzungen
  3. Anwendung starten
  4. Feature: Master Customer Timeline
  5. Feature: Master Timeline / PJM-Review
  6. Häufige Probleme
  7. Neue Version / Deinstallation
  8. Rückmeldung zum Test


1. Was ist in diesem Ordner?
---------------------------------------------------------------------
  MPP-Tool starten.cmd   Startdatei – NUR diese Datei doppelklicken
  mpptool-gui\           die Anwendung (nicht verschieben, nicht ändern)
  README.txt             diese Anleitung


2. Voraussetzungen
---------------------------------------------------------------------
  - Windows 10/11
  - Zugriff auf dieses Netzlaufwerk
  - ca. 300 MB freier Platz auf C: (lokale Kopie der Anwendung)
  - Java wird NICHT benötigt (ist in der Anwendung enthalten)
  - MS Project wird nur für die Master Customer Timeline benötigt, wenn
    eine .mpp-Datei entstehen soll (sonst entsteht eine .xml, siehe 4.)


3. Anwendung starten
---------------------------------------------------------------------
  0. Empfohlen: den ganzen Versionsordner zuerst lokal auf den eigenen
     Rechner kopieren (z. B. Desktop) und von dort starten – vom Netzlaufwerk
     aus ist es langsamer.
  1. "MPP-Tool starten.cmd" doppelklicken.
  2. Beim ERSTEN Start wird die Anwendung einmalig auf den eigenen Rechner
     kopiert (nach %LOCALAPPDATA%\mpptool\app, ca. 260 MB). Das dauert je
     nach Netz einige Minuten – das schwarze Fenster bitte offen lassen.
     Bei späteren Starts werden nur geänderte Dateien kopiert.
  3. Es öffnet sich das Startfenster "MPP-Auswertungstool" mit zwei Karten:
       - Master Timeline / PJM-Review
       - Master Customer Timeline
     Mit "Öffnen" das gewünschte Feature wählen.
     Mit "← Feature-Auswahl" (oben links) geht es zurück zum Startfenster.

  Hinweis: Der erste Klick auf "Master erstellen" bzw. "Importieren" dauert
  einige Sekunden länger (Java wird im Hintergrund gestartet).


4. Feature: Master Customer Timeline
---------------------------------------------------------------------
  Fügt eine oder mehrere .mpp-Dateien EINES Projekts als verknüpfte
  Unterprojekte in eine Master-Datei ein:
      PR_<Projektnummer>_MASTER_customer-timeline.mpp

  WICHTIG: Die Regeln (Farben, task status) werden IN den Eingabedateien
  gespeichert. Vorher legt das Tool automatisch eine Sicherung an:
      <Ausgabeordner>\Sicherung_Eingabedateien_<Datum_Uhrzeit>
  Für den Test daher am besten mit KOPIEN der Projektdateien arbeiten.
  Die Eingabedateien dürfen während des Laufs nicht geöffnet sein.

  Bedienung
    1. "Dateien hinzufügen …" klicken (oder Dateien ins Feld ziehen) und
       alle .mpp-Dateien des Projekts wählen.
       Namensschema: PR_<Projektnummer>_<Suffix>.mpp
       Beispiel:     PR_2618946_01.mpp, PR_2618946_02.mpp, PR_2618946_05.mpp
       Rechts unten erscheint eine Vorabprüfung, z. B.
       "✓ 4 Dateien, Projekt 2618946".
    2. Optional: Ausgabeordner wählen (Standard: Ordner der ersten Datei).
       Das Template ist bereits enthalten und muss nicht gewählt werden.
    3. Optional: Optionen setzen
       - Nur Vorgänge mit customer plan = Ja
       - Zusätzlich Excel-Datei erstellen
       - MSPDI-XML zusätzlich behalten
       - Planungsmodus der Quelle übernehmen (Standard: manuell geplant,
         damit Anfang/Ende exakt wie in den Quellen bleiben)
    4. "Master erstellen" klicken. Fortschritt und Hinweise stehen im
       Feld "Protokoll". Danach "Ausgabeordner öffnen".

  Was das Ergebnis enthält
    - Zeile 0 "MASTER_customer-timeline"
    - je Eingabedatei ein verknüpftes Unterprojekt; PSP-Code = Dateisuffix
      (_01 -> 1, _02 -> 2, _05 -> 5). Steckt eine Datei bereits als
      Unterprojekt in einer anderen (z. B. _05 in _03), wird sie nicht
      zusätzlich eingefügt (Hinweis im Protokoll).
    - Spalten und Spaltentitel wie im Template (Tabelle "Eingabe")
    - Farben nur in der Spalte task-ID:
        grün  = Input/Output Milestones, Machine Milestones (nur unter
                "Single Machines") – jeweils mit allen Unterpunkten
        ocker = Process Milestones – mit allen Unterpunkten
    - task status nur bei Einzelaufgaben; Sammelvorgänge bleiben leer
    - Vorgang zu 100 % erledigt (Haken in Spalte "Indikatoren"):
        open -> closed, open overdue -> closed overdue
    - Vorgänger/Nachfolger auf die neue Nummerierung umgestellt

  Ohne MS Project auf dem Rechner
    Es entsteht PR_<Projektnummer>_MASTER_customer-timeline.xml (alle
    Vorgänge als Kopie, keine Unterprojekte; Eingabedateien unverändert).
    Diese Datei in MS Project öffnen und als .mpp speichern.

  Fehlermeldungen
    "Projektfremde Datei"  – eine Datei hat eine andere Projektnummer. Die
                             Meldung listet alle gelesenen Nummern; die
                             falsche Datei aus der Liste entfernen.
    "Dateinamen prüfen"    – Suffix fehlt (z. B. PR_2618946.mpp) oder kommt
                             doppelt vor. Dateien nach Schema benennen.
    "Template ungültig"    – nur relevant, wenn ein eigenes Template gewählt
                             wurde; Feld "Template" leeren.


5. Feature: Master Timeline / PJM-Review
---------------------------------------------------------------------
  Auswertung von .mpp-Dateien: Statusübersicht, Timeline, Auswertung je
  Ressourcengruppe und Kalenderwoche, Export als PowerPoint/PDF.
    1. Input: "MS-Project-Datei importieren…" (oder "Demo-Daten" zum Ausprobieren)
    2. Vergleichsauswahl: Snapshots ankreuzen (jüngster = aktuell,
       davor = Vorwoche), Projektname, Auswertungsdatum, KW-Bereich,
       Ressourcengruppen
    3. Vorschau in den Tabs prüfen
    4. Export als PowerPoint oder PDF
  Die importierten Snapshots werden lokal gespeichert
  (%LOCALAPPDATA%\mpptool\data) und bleiben bei Updates erhalten.


6. Häufige Probleme
---------------------------------------------------------------------
  Start dauert sehr lange / nichts passiert
    Beim ersten Start wird kopiert (siehe 3.). Fenster offen lassen.

  "Anwendungsordner nicht gefunden"
    Das Netzlaufwerk ist nicht verbunden. Laufwerk verbinden und erneut
    starten. Eine bereits kopierte Version wird trotzdem gestartet.

  "Aktualisierung unvollständig – ist das Tool noch geöffnet?"
    Das Tool läuft noch. Alle Fenster schließen und neu starten.

  Windows SmartScreen / Antivirus blockiert den Start
    Nicht umgehen – bitte melden (siehe 8.), mit Screenshot der Meldung.

  Eingabedateien wiederherstellen
    Die Originale liegen im Ordner Sicherung_Eingabedateien_<Datum_Uhrzeit>
    im Ausgabeordner – einfach zurückkopieren.

  .mpp wird nicht erstellt, nur .xml
    MS Project ist nicht installiert oder konnte nicht gestartet werden.
    Die Meldung im Protokoll mitschicken.


7. Neue Version / Deinstallation
---------------------------------------------------------------------
  Neue Testversionen liegen in eigenen Ordnern
  (MPP-Tool_Test_<Datum>_<Version>). Immer die "MPP-Tool starten.cmd" im
  NEUESTEN Ordner verwenden – die lokale Kopie wird automatisch ersetzt.

  Deinstallation: Ordner %LOCALAPPDATA%\mpptool\app löschen.
  (%LOCALAPPDATA%\mpptool\data enthält die gespeicherten Snapshots des
  PJM-Reviews – nur löschen, wenn diese nicht mehr gebraucht werden.)


8. Rückmeldung zum Test
---------------------------------------------------------------------
  Das ist eine Testversion. Bitte per Mail an Jonas Adolf (Screenshots und
  Fehlermeldungen gern anhängen), mit:
    - Testversion (Ordnername) und Feature
    - was wurde geklickt, welche Dateien wurden verwendet
    - Text aus dem Feld "Protokoll" bzw. der Fehlermeldung
      (bei Fehlern "Details anzeigen" aufklappen und kopieren)
    - ggf. Screenshot

  Besonders wichtig in diesem Test:
    - Startet das Tool ohne Probleme (oder meldet sich der Virenscanner)?
    - Stimmen Spalten, PSP-Codes, Farbmarkierungen und task status?
    - Was fehlt oder ist unklar?
    - Entsteht die .mpp mit MS Project korrekt (Unterprojekte, PSP-Codes,
      Farben, task status, Tabelle "Eingabe")?
    - Startet die Anwendung ohne Antivirus-/Endpoint-Meldung?
