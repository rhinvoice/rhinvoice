# Änderungen

Hier stehen alle wichtigen Änderungen. Das Projekt folgt [Semantic Versioning](https://semver.org/);
vor 1.0 können Minor-Versionen inkompatible Änderungen enthalten.

## [Unreleased]

## [0.19.0] – 2026-12-30

### Neu
- Lieferscheine (ADR 0049). *Weitere Aktionen → Lieferschein erstellen …* auf einer
  ausgestellten Rechnung oder einem offenen oder angenommenen Angebot fragt, welche Positionen
  mitgehen, mit dem, was von jeder noch zu liefern ist, und öffnet einen Entwurf im gewohnten
  Editor: nur Mengen, keine Preise, Rabatte, Steuern, Summen, kein Bankkonto und kein
  Fälligkeitsdatum. *Erstellen* vergibt eine Nummer aus einem eigenen Nummernkreis
  (`L{YYYY}{NNNN}`, unter *Einstellungen → Nummernkreise*). Eine Bestellung kann in Teilen
  rausgehen: Die Lieferscheine einer Rechnung oder eines Angebots zählen zusammen, der nächste
  beginnt mit dem Rest, und das PDF zeigt *Bestellt* und *Geliefert* mit einer Liste dessen,
  was mit separater Lieferung folgt. Das PDF nutzt die Druckvorlage und die Lieferadresse des
  Kunden, falls erfasst, nennt die Rechnung oder das Angebot, zu dem es gehört, und endet mit
  einer Zeile für die Unterschrift des Empfängers, die sich in der Druckvorlage abschalten
  lässt. Die Rechnung verlinkt ihre Lieferscheine,
  und die Rechnungsliste zeigt unter der Nummer «2 Lieferscheine», dazu eine eigene Ansicht
  *Lieferscheine*. Ein falscher Lieferschein wird ohne Stornorechnung storniert und zählt dann
  nicht mehr als geliefert; jede danach ausgegebene Kopie trägt den Stempel «Storniert».
  Lieferscheine gehen mit einer eigenen Vorlage per E-Mail und zählen nie zu Umsatz, offenen
  Beträgen oder Mahnungen.

### Behoben
- Die Papiervorschau im Editor und unter *Einstellungen → Druckvorlage* zeigt die Fusszeile so,
  wie das PDF sie druckt: drei Spalten, Firma und Kontakt links, an denselben Stellen und in
  derselben Schrift. Mit *Bankverbindung: Alle Konten* und einer langen Bankzeile lief ihre
  rechte Spalte über den Seitenrand. PDFs ändern sich nicht.

## [0.18.0] – 2026-12-08

### Neu
- Eine *Abteilung* bei Firmenkunden (#118), neben der Kontaktperson. Die Adresse nennt sie
  direkt unter dem Firmennamen, vor der Zeile «z. Hd.», wie es DIN 5008 und die Post vorsehen.
  Ausgestellte Dokumente behalten die Adresse vom Ausstellen. Die E-Rechnung erlaubt einen
  Ansprechpartner beim Käufer (BT-56): die Kontaktperson oder, wenn keine eingetragen ist, die
  Abteilung. Im QR-Zahlteil unter «Zahlbar durch» fehlt sie, weil die QR-Rechnung dafür kein
  Feld hat. Der Kundenimport nimmt eine Spalte *Abteilung*, und die
  Kundensuche findet sie.

## [0.17.0] – 2026-12-04

### Neu
- Weitere Währungen (#104). *Einstellungen → Währungen* listet die angebotenen Währungen, zu
  Beginn CHF und EUR; *Aus Liste hinzufügen …* fügt jede Währung nach ISO 4217 mit höchstens
  zwei Nachkommastellen hinzu, etwa USD, GBP, SEK oder JPY. Die Liste lässt sich sortieren wie
  die Einheiten; Entfernen löscht eine unbenutzte Währung und blendet eine benutzte aus, die über
  dieselbe Liste zurückkommt. Rechnungen, Angebote, Kunden, Bankkonten, Artikelpreise und
  Mahngebühren nehmen jede angebotene Währung; Beträge zeigen die Nachkommastellen ihrer
  Währung (Yen keine).
- Steuer von Rechnungen in Fremdwährung in der Landeswährung. Eine Rechnung mit Steuer in einer
  anderen Währung als der des Landes fragt nach dem Kurs, mit dem die Buchhaltung umrechnet,
  samt Quelle und Datum: Pflicht in Deutschland und Österreich (§ 11 Abs. 1 Z 3 lit. f UStG 1994,
  Art. 230 MwStSystRL), freiwillig in der Schweiz und in Liechtenstein. Das PDF nennt die Steuer
  pro Satz in CHF oder EUR mit dem Kurs, die E-Rechnung enthält sie als BT-6 und BT-111.
  Rhinvoice holt keine Kurse.
- Artikel zeigen den Preis in der Währung der Firma; Preise in anderen Währungen kommen über
  *Preis in anderer Währung* dazu.
- Mahngebühren pro Währung.

### Geändert
- Importe lesen jede angebotene Währung an ihrem ISO-Code.
- Eigene PDF-Vorlagen in einem Theme-Ordner drucken die Steuer in der Landeswährung erst, wenn
  sie den neuen Block `converted_vat` aus `document.html.j2` übernehmen; österreichische
  Rechnungen in Fremdwährung brauchen ihn.

### Behoben
- QR-Rechnungen in EUR gehen immer auf die IBAN mit Creditor Reference (`RF…`), auch wenn das
  Konto eine QR-IBAN hat. Seit den Implementation Guidelines QR-bill 2.4 von SIX (gültig ab
  14. November 2026) ist die QR-IBAN mit QR-Referenz nur für CHF vorgesehen. Die eingebettete
  E-Rechnung nennt dieselbe IBAN als SEPA-Überweisung.

## [0.16.0] – 2026-11-29

### Neu
- Nummern nach Geschäftsjahr (#101). *Einstellungen → Nummernkreise* beginnt mit *Geschäftsjahr
  beginnt im*: Nummernkreise mit *Jährlich zurücksetzen* beginnen dann in diesem Monat neu, und
  `{YYYY}` und `{YY}` stehen für das Jahr, in dem das Geschäftsjahr begonnen hat. Die neuen
  Platzhalter `{YYYY+1}` und `{YY+1}` ergeben das Jahr danach, so nummeriert
  `{YYYY}{YY+1}-{NNN}` ab dem 1. Oktober 2026 mit 202627-001. Voreingestellt ist Januar, es
  ändert sich also nichts, solange Sie keinen anderen Monat wählen; ein anderer Monat setzt den
  Zähler des laufenden Geschäftsjahrs nie zurück.
- Beim Ausstellen einer Rechnung, Fertigstellen eines Angebots oder Stornieren einer Rechnung
  sagt der Dialog, wenn das Dokument das erste eines neuen Jahres ist, und nennt seine Nummer.

### Behoben
- Das Löschen eines Steuersatzes, den ein Entwurf oder Artikel im selben Moment zu verwenden
  begann, endet nicht mehr mit einem Serverfehler; der Satz bleibt, mit dem üblichen Hinweis,
  ihn stattdessen auszublenden (#105).
- *Einstellungen → Nummernkreise* zeigt den Zähler nach zwischendurch ausgestellten Rechnungen.
  Vorher konnte das Speichern einer Änderung dort eine schon vergebene Nummer anbieten und
  scheiterte mit «Etwas ist schiefgelaufen»; ein Zähler, dessen Nummer vergeben ist, sagt das
  jetzt beim Zähler.

## [0.15.0] – 2026-11-19

### Neu
- *Duplizieren* bei Artikeln und wiederkehrenden Rechnungen. Es öffnet einen neuen Artikel oder
  Plan, ausgefüllt mit dem, von dem Sie kommen; gespeichert wird erst, wenn Sie speichern. Die
  Kopie eines Artikels bekommt die nächste Nummer, die Kopie eines Plans beginnt heute und behält
  ein Enddatum, das noch bevorsteht.

## [0.14.0] – 2026-11-14

### Neu
- Eigene Einheiten pro Firma (*Einstellungen → Einheiten*): Jede Einheit hat die Bezeichnung, die
  auf der Rechnung steht, eine Beschreibung für Sie, ihren Code der Einheitenliste von EN 16931
  für die E-Rechnung (UN/ECE-Empfehlungen 20 und 21, beim Speichern geprüft) und auf Wunsch eine
  eigene Bezeichnung auf Rechnungen in den anderen Sprachen. Jede Firma beginnt mit den
  bisherigen Einheiten, in der Sprache ihrer Dokumente; *Aus Vorlage …* ergänzt gängige nach
  Gruppen, darunter dz (Doppelzentner, DTN), Hektar, Karton und Palette. Die Liste bestimmt die
  Reihenfolge der Auswahl, sortiert durch Ziehen, die Pfeile oder Alt+↑/↓. *Entfernen* löscht
  eine Einheit, die nichts verwendet, und blendet eine verwendete aus; ausgestellte Dokumente
  behalten Code und Bezeichnung, mit denen sie ausgestellt wurden (#95).

### Geändert
- Angebote: *Fertigstellen* statt *Als versendet markieren*. Das Angebot erhält damit seine
  Nummer und ist gesperrt; erst dann ist es bereit für PDF und E-Mail. Der Status eines solchen
  Angebots heisst *Offen* statt *Versendet*; ein per E-Mail verschicktes Angebot nennt das
  weiterhin in seinem Verlauf.

## [0.13.0] – 2026-11-13

### Neu
- `{DD}` in Nummernmustern: der Tag, an dem die Nummer vergeben wird, bei Dokumenten der Tag des
  Ausstellens, z. B. `R{YYYY}{MM}{DD}-{NN}` (#86).
- Eigene Steuersätze pro Firma (*Einstellungen → Steuersätze*): Jeder Satz hat einen Namen, seine
  Art für die E-Rechnung (S, Z oder E), einen Befreiungsgrund, einen Hinweis für die Rechnung und
  Prozentsätze mit dem Datum, ab dem sie gelten; eine Änderung wird mit *Satz ändern ab Datum …*
  ergänzt. Jede Firma beginnt mit den Sätzen ihres Landes, weitere Vorlagen übernehmen Sie mit
  *Aus Vorlage …*, darunter die Durchschnittssätze nach § 24 UStG (5,5 %, 19 %, seit 2025 7,8 %).
  Beim Speichern prüft Rhinvoice die Regeln von EN 16931 (S über 0 %, Z und E mit 0 %, E mit
  Grund), damit die E-Rechnung gültig bleibt. Positionen und Artikel wählen einen Satz, geteilt
  in steuerpflichtig und ohne Steuer; verwendete Sätze werden ausgeblendet statt gelöscht, und
  ausgestellte Dokumente behalten den Satz, mit dem sie ausgestellt wurden (#80).
- Optionale und alternative Positionen in Angeboten: *Im Total* einer Position ist *Ja*,
  *Optional* oder *Alternative zu Pos. …*. Solche Positionen zeigen ihren Betrag in Klammern, grau,
  mit einem Vermerk im PDF und einem Hinweis unter den Summen; MWST, Rabatt und Total lassen sie
  aus. *In Rechnung umwandeln* fragt dann, welche Positionen der Kunde genommen hat, mit dem
  Total der Auswahl, und die Rechnung erhält sie als normale Positionen (#87).

### Geändert
- Der Editor nummeriert Positionen wie das PDF: Textzeilen und durchlaufende Posten haben keine
  Nummer, *Position 3* im Editor ist also auch auf dem Papier Position 3.

### Behoben
- Angebote sagen nicht mehr, eine ausgeblendete Angabe stehe «nur in der E-Rechnung» oder die
  Referenz sei für die XRechnung nötig: Ein Angebot hat keine E-Rechnung. Eine in der Druckvorlage
  ausgeblendete Angabe heisst dort jetzt «Nicht im PDF».

## [0.12.0] – 2026-11-12

### Neu
- Die Angaben oben rechts auf Dokumenten in eigener Reihenfolge (*Einstellungen → Druckvorlage*,
  *Angaben oben rechts*): Kundennummer, Fälligkeit, Leistungsdatum und Referenz lassen sich
  ausblenden, das Leistungsdatum mit dem Hinweis, dass es Pflicht ist (#60). Felder ergänzen
  Projekt, Vertragsnummer, Bestellnummer, Auftragsnummer, Lieferschein, Vergabe- oder Losnummer,
  Objekt oder Kostenstelle: Jede Rechnung und jedes Angebot fragt die Werte neben den Daten ab,
  druckt sie, wenn sie ausgefüllt sind, und schreibt sie in die E-Rechnung (BT-11 bis BT-19).
  Eigene Felder mit frei gewählter Bezeichnung stehen im PDF (#62).
- Mehrere Druckvorlagen (*Einstellungen → Druckvorlage*): Eine ist der Standard, ein Kunde oder
  eine Rechnung kann eine andere nehmen, gewählt beim Kunden und oben im Editor. Jede
  Vorlage hat ihre eigene Gestaltung, Logoposition, Angaben oben rechts und Fusszeile.
  *Muster-PDF* lädt die neueste Rechnung mit einer Vorlage herunter, als Muster markiert, zum
  Versand vor dem Umstellen. Ausgestellte Dokumente behalten ihre Vorlage; Kunden und Entwürfe
  einer gelöschten nehmen den Standard (#48).

### Behoben
- Texte mit den Zeichen U+FFFE oder U+FFFF werden abgelehnt: XML erlaubt sie nicht, und sie
  machten die E-Rechnung ungültig.

## [0.11.0] – 2026-11-09

### Neu
- *Anhänge* auch bei neuen Rechnungen und Angeboten: *PDF hinzufügen* geht schon vor dem ersten
  Speichern. Die PDFs warten im Browser und werden beim Speichern des Entwurfs angehängt; ein neues
  Dokument, das nie gespeichert wird, hinterlässt nichts (#75).

### Behoben
- Beim Speichern oder Ausstellen einer neuen Rechnung oder eines neuen Angebots bleiben *Speichern* und
  *Ausstellen* gesperrt, bis alles erledigt ist, und der geklickte Button zeigt, dass er arbeitet.
  Bisher wurden sie schon nach dem Anlegen des Entwurfs wieder frei, und ein weiterer Klick legte
  ein zweites Dokument an.
- Jeder Button, der speichert, sendet, druckt oder etwas ändert, tut das pro Klick einmal: Er
  bleibt mit einem Ladekreis gesperrt, bis seine Arbeit erledigt ist, und wird bei einem Fehler
  wieder frei. Bisher konnte ein gedrücktes ⌘↵ / Strg+↵ einen Kunden oder Artikel mehrfach
  anlegen, Enter beim Schliessen des Zahlungsdialogs eine Zahlung doppelt erfassen, und eine
  E-Mail ging doppelt hinaus, wenn ihr Dialog während des Sendens geschlossen und wieder geöffnet
  wurde; auch Duplizieren, Drucken und das Bestätigen von Dialogen konnten doppelt laufen. Das
  Löschen einer Import-Vorlage meldet jetzt einen Fehler.
- Eine Aktion, deren Antwort unterwegs verloren ging, etwa bei einem WLAN-Abbruch oder im
  Ruhezustand, läuft beim erneuten Versuch nicht mehr doppelt: Anlegen, Ausstellen, Zahlen,
  Senden, Hochladen und Importieren tragen einen `Idempotency-Key`, und der Server beantwortet
  die Wiederholung mit der ersten Antwort (ADR 0041, #77). Lässt sich nicht sagen, ob die erste
  durchgegangen ist, meldet er das, statt sie nochmals auszuführen. Das Setup eines Updates
  lässt sich nicht zweimal starten.
- Die Tastenkürzel melden keinen Fehler mehr in der Browser-Konsole, wenn Chrome ein Feld
  automatisch ausfüllt.

## [0.10.0] – 2026-11-05

### Neu
- Durchlaufende Posten, etwa im Namen und für Rechnung des Kunden bezahlte Gebühren: Der
  *Steuersatz* einer Position und eines Artikels bietet *Durchlaufender Posten (ohne MWST)* bzw.
  *(ohne USt.)*, nur für Fremdrechnungen auf den Namen des Kunden. Solche Positionen haben keine
  Steuer und keinen Rabatt auf das Dokument, zählen voll zu Total, QR-Codes, Zahlungen und Mahnungen
  und stehen in einem eigenen Block nach den Steuerzeilen, mehrere mit ihrer Summe. Im Dashboard
  sind sie kein Umsatz; der Export zeigt sie in einer eigenen Spalte, die E-Rechnung als Kategorie E
  mit VATEX-EU-79-C. Der Artikelimport liest «durchlaufend» und «pass-through» (#46).

### Geändert
- Der Export für die Buchhaltung hat eine Spalte *Rundung*, wenn ein Beleg darin gerundet wurde:
  Mit ihr ergeben die Beträge genau *Brutto*.
- Eine ZIP-Datei des Exports fasst höchstens 2 GB; darüber bittet der Export um einen kürzeren
  Zeitraum.

### Behoben
- Im Programm für Windows und Mac speichert ein Klick auf einen Anhang oder das PDF einer Mahnung
  die Datei. Bisher öffnete sich der Standardbrowser und meldete nur «session expired». Auch der
  Button *PDF* eines Belegs speichert die Datei dort.
- Im Programm auf dem Mac und in Safari öffnet ein Klick auf eine Zeile der Belegliste diesen Beleg.
  Bisher öffnete er den letzten der Liste, egal welche Zeile angeklickt wurde.

## [0.9.0] – 2026-11-01

### Neu
- Das Bankkonto lässt sich pro Angebot und Rechnung wählen: Hat die Währung des Dokuments mehr
  als ein Konto, zeigt die Karte *Daten* im Editor die *Bankverbindung*, mit dem Standardkonto
  vorgewählt. Wiederkehrende Rechnungen geben die Wahl an ihre Rechnungen weiter. Entwürfe und
  Pläne, deren Konto gelöscht wird, nehmen wieder das Standardkonto; ausgestellte Dokumente
  behalten ihres (#45).
- Konten von Dritten, etwa eines Finanzdienstleisters, der die Zahlung einzieht: *Konto gehört
  einem Dritten* ankreuzen und die Adresse des Kontoinhabers erfassen. Dokumente auf dieses Konto
  nennen Zahlungsempfänger, IBAN und BIC in einer kleinen Tabelle, die mit den
  Zahlungsbedingungen auf einer Seite bleibt, die QR-Rechnung nennt ihn mit dieser Adresse, die
  E-Rechnung nennt ihn als Zahlungsempfänger (BG-10). In der Fusszeile erscheint ein solches
  Konto nur auf Dokumenten, die an es bezahlt werden. Die Demos zeigen eine Rechnung, die ein
  solcher Dienstleister einzieht.
- Platzhalter `{kontoinhaber}` und `{kontoinhaber_adresse}` für Texte und E-Mails: der Inhaber
  des Kontos, auf das das Dokument bezahlt wird, und seine Adresse auf einer Zeile, die eines
  Dritten oder bei eigenen Konten die der Firma. Ein Zahlungstext, der den Dienstleister nennt, an
  den Forderungen abgetreten sind, folgt so dem Konto, das auf der Rechnung gewählt ist.
- *Einstellungen → Druckvorlage → Fusszeile*: Die Bankverbindung lässt sich weglassen (*Keine*).
  Zahlungsangaben und QR-Codes bleiben.
- *Teilen* auf einem ausgestellten Dokument gibt sein PDF an das Teilen-Menü des Handys (und von
  Safari auf dem Mac) weiter, etwa an Mail oder einen Messenger. Browser, die keine Dateien teilen
  können, zeigen den Knopf nicht.
- *Rechnungen → Exportieren* lädt die ausgestellten Rechnungen und Stornorechnungen eines Monats,
  Quartals, Jahres oder freien Zeitraums nach Rechnungsdatum für die Buchhaltung herunter: als
  Excel, CSV (UTF-8, Semikolon, Dezimaltrennzeichen der Firma) oder PDF-Liste, mit Netto und
  Steuer pro Satz, Zahlungen, offenen und abgeschriebenen Beträgen und Summen pro Währung.
  *Rechnungs-PDFs als ZIP beilegen* legt jedes PDF mit seiner Nummer als Namen neben die Liste.
  Aus einem früheren Programm übernommene Rechnungen sind mit ihrem Original-PDF dabei (#47).
- *Anhänge* an gespeicherten Entwürfen von Rechnungen und Angeboten: *PDF hinzufügen* hängt bis zu
  10 PDFs mit zusammen bis zu 20 MB an, damit sie in eine E-Mail passen, etwa die Fremdrechnung
  eines durchlaufenden Postens; eine Datei darüber hinaus lehnt das Hochladen ab. Das Ausstellen
  friert sie mit dem Dokument ein. Per E-Mail gehen sie nach PDF und XRechnung mit, und
  die ZIP-Datei des Exports legt sie neben das PDF des Dokuments (#46).

### Geändert
- Im Editor angekreuzte Textbausteine sind durch eine Leerzeile getrennt, und eine Leerzeile in
  einem Text druckt als kleiner Abstand zwischen Absätzen statt als ganze leere Zeile.
- Ein neues Angebot und eine neue Rechnung beginnen mit heute als *Datum*, ebenso Duplikate und
  Rechnungen aus einem Angebot. Das Feld bleibt änderbar; geleert nimmt das Dokument wie bisher
  das Datum des Ausstellens. Bestehende Entwürfe behalten ihre Daten, wiederkehrende Rechnungen
  datiert ihr Plan.

### Behoben
- Das Ausstellen meldet keinen Fehler mehr, wenn die Rechnung ausgestellt ist, ihr PDF aber nicht
  sofort gespeichert werden konnte. Der Editor blieb auf dem Entwurf stehen und späteres Speichern
  schlug fehl; jetzt öffnet sich die ausgestellte Rechnung, und ihr erster Download speichert das
  PDF. Das Ausstellen merkt sich das Logo des Tages, so zeigt ein solches PDF es auch dann, wenn
  das Logo inzwischen geändert wurde.

## [0.8.8] – 2026-10-27

### Behoben
- Eine Stornorechnung bietet nicht mehr *Als bezahlt markieren* und *Zahlung erfassen* an: Sie hebt
  ihre Rechnung auf, bezahlt wird sie nicht. Rhinvoice hat eine solche Zahlung schon vorher
  abgelehnt, aber mit einer unklaren Meldung.

## [0.8.7] – 2026-10-27

### Neu
- *Einstellungen → Bankkonten* weist darauf hin, dass ein Schweizer Euro-Konto seinen BIC braucht:
  Ohne ihn bekommen Euro-Rechnungen an Kunden in der EU keinen EPC-QR-Code.

### Geändert
- Eine Installation nennt ihren Hersteller nur noch unter *Über Rhinvoice*: Unten in der
  Navigation steht nur die Version, und weder die Anmeldeseite noch das Startfenster der Programme
  für Windows und Mac zeigen «made by webberz». Die öffentlichen Demos tun es weiterhin, neben
  ihren rechtlichen Angaben.
- Die öffentlichen Demos sagen in ihrem Hinweisband, dass ihre Bankkonten Beispielkonten sind und
  nichts überwiesen werden soll. Bank-Apps lehnen dort den Schweizer QR-Code einer CHF-Rechnung ab,
  weil die Beispiel-QR-IBAN von SIX zu keiner Bank gehört; die häufigen Fragen erklären es.

### Behoben
- In der Schweizer Demo tragen Euro-Rechnungen an Kunden im EWR den EPC-QR-Code: Ihrem
  Euro-Konto fehlte der BIC, den ein Schweizer Konto für den Code braucht.

## [0.8.6] – 2026-10-26

### Geändert
- Die Programme für Windows und Mac sind signiert. Die Mac-Apps (Rhinvoice und Rhinvoice Beta)
  tragen das Apple-Zertifikat des Herstellers und sind von Apple beglaubigt (notarisiert): macOS
  öffnet sie gleich beim ersten Start, ohne den Umweg über *Systemeinstellungen → Datenschutz &
  Sicherheit → Dennoch öffnen*. Die Setups für Windows sind mit Azure Artifact Signing signiert,
  Windows zeigt ihren Herausgeber an; solange das Zertifikat neu ist, kann SmartScreen trotzdem
  einmal nachfragen.
- Auf dem Mac heisst das laufende Programm *Rhinvoice Helper* (*Rhinvoice Beta Helper*) statt
  *python3*, in der Aktivitätsanzeige und in Firewalls wie Little Snitch, etwa beim Prüfen auf
  Updates.

## [0.8.5] – 2026-10-24

### Geändert
- Jede Sache hat einen Buchstaben auf der Tastatur, in jeder Sprache derselbe: allein legt er
  sie neu an, nach *G* öffnet er die Liste. **I** neue Rechnung (**N** geht weiter), **Q** neues
  Angebot, **C** neuer Kunde, **A** neuer Artikel; *G Q* führt zu den Angeboten (*G O* geht
  weiter). **C** und **A** gingen bisher nur in der Kunden- bzw. Artikelliste; die
  Befehlspalette zeigt sie jetzt an.

## [0.8.4] – 2026-10-19

### Neu
- Die erste Rechnung führt nicht mehr in eine Sackgasse. Eine neue Rechnung sagt oben, wenn es
  noch keinen Kunden gibt; die Kundensuche bietet «…» als neuen Kunden anlegen an, wenn sie
  nichts findet. Das ganze Kundenformular öffnet sich neben der Rechnung, und der gespeicherte
  Kunde ist gewählt. Was fürs Ausstellen noch fehlt (ein Bankkonto in der Währung der Rechnung,
  die MWST-Nummer oder Steuernummer der Firma, die UID des Kunden), steht schon beim Schreiben
  oben im Editor, mit Knöpfen, die das passende Formular öffnen; der Entwurf speichert trotzdem,
  und *Ausstellen* führt zuerst dorthin. Die Entwurfsvorschau der API nennt das als
  `issue_blockers`.
- *Als Artikel speichern* neben *Übernehmen* behält eine getippte Position als Artikel, damit
  die Suche in der Zeile sie beim nächsten Mal findet.

### Geändert
- Der Hinweis auf eine neue Version zeigt einer Docker-Installation, die `latest` folgt, nur
  den Befehl `docker compose pull && docker compose up -d`; die Zeile für `.env` erscheint nur,
  wenn `.env` eine feste Version hat. Laden Sie dazu einmal die aktuelle `deploy/compose.yml`
  herunter, sie sagt dem Programm, wie `.env` eingestellt ist; mit einer älteren zeigt der
  Hinweis die Zeile «Nur wenn .env eine feste Version hat».

### Behoben
- Rhinvoice Beta bietet jetzt auch einen neueren Testkandidaten mit derselben Versionsnummer
  als Update an, zum Beispiel `v0.8.4-rc.3` nach `v0.8.4-rc.2`, und zeigt den Testkandidaten
  neben der Version an. Er wird wie jedes Update installiert und, wenn er nicht startet,
  zurückgenommen (ADR 0035). Installationen von Rhinvoice Beta brauchen dafür einmal ein
  Setup ab 0.8.4.
- In einer neuen Rechnung entfernt «Verwerfen» die leere erste Position. Bisher wurde sie
  geprüft und blieb mit «Bitte ausfüllen.» offen.
- Zahlenfelder nennen den erlaubten Bereich, wenn ein Wert nicht passt, zum Beispiel «Bitte
  eine Zahl von 0 bis 100 eingeben.» bei einem Rabatt von −12 oder 150. Das Beispiel in der
  Meldung für eine Eingabe, die keine Zahl ist, folgt dem Zahlenformat der Installation.
- Die Vorschau unter Einstellungen › Druckvorlage zeigt vor dem ersten Kunden eine
  Beispielrechnung an einen erfundenen Kunden statt einer Fehlermeldung.
- Beim Öffnen eines Formulars meldet die Browser-Konsole kein blockiertes Skript mehr, auch
  nicht den Hinweis «'script-src' was not explicitly set»: Die Formularprüfung versucht kein
  `eval` mehr, das die Content-Security-Policy verbietet.

## [0.8.3] – 2026-10-18

### Sicherheit
- Die Updates der Desktop-Programme prüfen strenger: Ein heruntergeladenes Setup wird direkt
  vor dem Start nochmals geprüft (auf dem Mac auch, bevor das Disk-Image geöffnet wird) und
  gelöscht, wenn es sich verändert hat; es lädt nur noch ein Setup aufs Mal; Release-Angaben
  mit unerwarteter Version, Adresse oder Prüfsumme werden ignoriert; ein Update-Ordner, den das
  Programm nicht selbst vollständig heruntergeladen und geprüft hat, wird neu geladen statt
  gestartet.
- Die Programme für Windows und Mac suchen keine Python-Module mehr im Ordner, aus dem sie
  gestartet wurden (`python -P`). Das gilt für Installationen ab dem nächsten Setup; der Befehl
  zum Wiederherstellen eines Backups unter Windows enthält jetzt `-P`.
- Rhinvoice zählt die Grösse einer Anfrage jetzt, während sie ankommt: Eine Anfrage in
  Stücken wird bei derselben Grenze abgelehnt wie jede andere (ADR 0034).
- Die grösseren Grenzen für Importe und Dateien gelten nur für Datei-Uploads; jede andere
  Anfrage ist auf 2 MB begrenzt.
- Das Programm für Windows und Mac antwortet nur noch auf Anfragen an seine eigene Adresse
  (127.0.0.1 oder localhost); eine Webseite erreicht es nicht unter einem anderen Namen.
- Jede Installation begrenzt Anmeldungen sowie das Ändern und Zurücksetzen von Passwörtern auf 10 pro
  Minute und Adresse.
- Der PDF-Drucker des Programms für Windows und Mac führt keine Skripte aus und lädt nichts
  aus dem Netz, wie das Docker-Setup.
- Dateinamen von Anhängen verlieren Steuerzeichen, bevor sie zurückgesendet werden.
- `.env.example` enthält kein Platzhalter-Passwort für die Datenbank mehr: Docker Compose
  startet erst, wenn Sie eines setzen.

### Geändert
- Rhinvoice Beta hat ein eigenes Icon: das von Rhinvoice mit einer gestreiften Kante unten,
  damit sich die beiden Apps im Dock, in der Taskleiste, im Startmenü und auf der Startkarte
  leicht unterscheiden.

### Behoben
- Windows auf ARM (z. B. in Parallels auf einem Mac) erhält Updates jetzt im Programm statt
  eines Links auf die Release-Seite: Das Programm fragt nach dem Paket seiner eigenen
  x64-Laufzeit, nicht nach dem des Prozessors. Installationen bis 0.8.2 brauchen einmal das
  neue Setup.

## [0.8.2] – 2026-10-18

### Hinzugefügt
- Ein neues Setup für Windows oder Mac installiert sich jetzt aus dem Programm heraus:
  **Jetzt aktualisieren** lädt es im Hintergrund mit Fortschrittsanzeige, prüft es wie ein
  Update, schliesst Rhinvoice nach einer Rückfrage, installiert die neue Version und startet
  sie wieder. Auf dem Mac wird die App an Ort und Stelle ersetzt; klappt das nicht, öffnet
  sich das Setup. **Setup selbst herunterladen** bleibt für einen gescheiterten Download
  (ADR 0031).

### Geändert
- Bevor Rhinvoice für ein Update schliesst oder neu startet, fragt es nach und sagt, wenn ein
  Formular noch ungespeicherte Änderungen hat; **Später** lässt alles, wie es ist.

### Behoben
- Ein Windows-Setup, das lief, während Rhinvoice offen war, brach bei Dateien in Gebrauch ab
  („DeleteFile schlug fehl; Code 5“). Das Setup bittet jetzt darum, Rhinvoice zu schliessen, und
  prüft nach jedem OK erneut, ob es zu ist, schliesst auch, was Python-Module offen hält, und
  hält eine noch laufende Datenbank an, bevor es Dateien ersetzt.
- Die Fehlerübersicht oben in einem Formular nennt jetzt zu jeder Meldung das Feld
  („PLZ: Bitte ausfüllen.“), nicht nur die Meldung.

## [0.8.1] – 2026-10-18

### Geändert
- Testkandidaten für Windows und Mac kommen als **Rhinvoice Beta**, ein eigenes Programm, das
  neben Rhinvoice installiert wird: mit eigenem Namen, eigenen Verknüpfungen, eigenem Eintrag
  zum Deinstallieren, eigenem Datenordner (`%LOCALAPPDATA%\Rhinvoice Beta`,
  `~/Library/Application Support/Rhinvoice Beta`), eigenen Logs und eigenem Backup-Ordner. Ein
  Testkandidat berührt die Daten von Rhinvoice nicht mehr. Rhinvoice Beta bekommt neuere
  Testkandidaten als Update angeboten, Rhinvoice nur freigegebene Versionen, auch mit
  `"update_channel": "test"` in `rhinvoice.json`, das nicht mehr gelesen wird.
- Auf dem Mac heisst Rhinvoice für das System jetzt `ch.webberz.rhinvoice`. Nach der Installation
  des nächsten Setups (nicht nach einem Update in der App) melden Sie sich einmal neu an; die
  Daten bleiben.

### Behoben
- Auf dem Mac verschwindet das Fenster der alten Version, wenn ein Update Rhinvoice neu startet.
  Bisher blieb es eingefroren neben dem Fenster der neuen Version stehen, mit einem zweiten
  Rhinvoice-Symbol im Dock. Das gilt für Updates ab dieser Version: Beim Update auf sie bleibt
  das eingefrorene Fenster noch einmal stehen; das Schliessen des neuen Fensters beendet beide.

## [0.8.0] – 2026-10-17

### Neu
- Die Programme für Windows und Mac können die Update-Prüfung abschalten: `"update_check": false`
  in `rhinvoice.json` (Docker: `RHINVOICE_UPDATE_CHECK=false`).
- Kunden in Deutschland haben das Feld **Leitweg-ID oder feste Käuferreferenz**. Einmal
  eingetragen, ist es die Käuferreferenz jeder XRechnung an diesen Kunden; sonst gilt wie bisher
  die *Referenz* der Rechnung, und neben einer Leitweg-ID steht die *Referenz* als
  Bestellreferenz (BT-13) in der E-Rechnung. Ausgestellte Rechnungen behalten den Wert vom Tag
  des Ausstellens.
  Der Kundenimport erkennt eine Spalte «Leitweg-ID».
- Bei Kunden in Deutschland nennt der Dialog vor dem Ausstellen auch, was der XRechnung fehlt,
  solange sich die Rechnung noch ergänzen lässt. Der Editor zeigt unter *Referenz*, ob die
  Leitweg-ID des Kunden gilt oder für die XRechnung eine Referenz nötig ist.
- Dokumente auf **Französisch** und **Italienisch**, so wie man sie in der Schweiz schreibt:
  Rechnungen, Offerten, Stornorechnungen, Mahnungen, E-Mails, Textbausteine und der Zahlteil der
  QR-Rechnung. Die gesetzlichen Hinweise von Firmen in der Schweiz und in Liechtenstein verwenden
  die Begriffe des MWSTG in seiner französischen (LTVA) und italienischen (LIVA) Fassung, Firmen in
  Deutschland und Österreich bekommen die Angaben der MWST-Richtlinie der EU («Autoliquidation»,
  «inversione contabile»). Die Sprache wählen Sie pro Dokument, pro Kunde oder als Vorgabe der
  Firma; im Mahnwesen gibt es pro Stufe einen französischen und einen italienischen Text.
- Die Oberfläche auf **Französisch** und **Italienisch** (Schweizer Varianten): *Français* oder
  *Italiano* über das Globus-Symbol wählen; ein Browser auf Französisch oder Italienisch öffnet
  Rhinvoice gleich in dieser Sprache. Beträge und Daten bleiben im Schweizer Format
  (`CHF 1’234.50`, `05.01.2026`). Beide Sprachen sind maschinell übersetzt; das Sprachmenü und
  *Über Rhinvoice* sagen das und bitten um Korrekturen.
- rhinvoice.com auf Französisch (`/fr/`) und Italienisch (`/it/`), mit Impressum und
  Datenschutzerklärung. Auch die Dokumentation gibt es auf Französisch und Italienisch, alle
  Seiten. Diese Texte sind maschinell übersetzt und sagen das oben, mit einem Link für Hinweise zur
  Übersetzung.

## [0.7.4] – 2026-10-16

### Neu
- *Über Rhinvoice* hat **Problem melden**: Es kopiert Version, System und das Ende des Protokolls
  (Programme für Windows und Mac) und öffnet einen Fehlerbericht auf GitHub. Nichts wird von selbst verschickt.
- Ein Testkanal für Updates: `RHINVOICE_UPDATE_CHANNEL=test` (bzw. `"update_channel": "test"` in
  `rhinvoice.json` der Programme) bietet auch Testkandidaten an, für Testinstallationen.
- Die Programme für Windows und Mac öffnen ihr Fenster dort, wo es geschlossen wurde, und so
  gross, wie es war (oder maximiert).

### Behoben
- Beim ersten Öffnen einer Seite wird nicht mehr kurz das ganze Fenster leer, die Navigation
  bleibt stehen. Die Programme für Windows und Mac laden alle Seiten kurz nach dem Start.
- Unter Windows öffnen sich Startkarte und Programmfenster in der Mitte des Hauptbildschirms
  und nicht mehr oben links.

## [0.7.3] – 2026-10-15

### Neu
- *Über Rhinvoice* hat eine Schaltfläche **Nach Updates suchen**, die sofort nach einer neuen Version fragt.
- Die Programme für Windows und Mac zeigen gleich nach dem Doppelklick eine Startkarte mit dem
  Logo und dem aktuellen Schritt, bis ihr Fenster offen ist.

### Geändert
- Ein zweiter Start des Programms für Windows und Mac holt das offene Fenster nach vorne, statt
  ein weiteres zu öffnen.

### Behoben
- Der Hinweis auf eine neue Version erscheint innerhalb einer Minute nach dem Start. Die Seite
  fragte vor der ersten Prüfung nach und wartete danach eine Stunde.

## [0.7.2] – 2026-10-15

### Behoben
- Mahnwesen, wiederkehrende Rechnungen und die Importe führen über dem Titel zurück zu ihrer
  Liste, wie die Dokumente.

## [0.7.1] – 2026-10-15

### Geändert
- Die Setups für Windows und Mac sind kleiner: Das Disk-Image für den Mac ist mit LZMA gepackt,
  und das mitgelieferte Python lässt weg, was Rhinvoice nie braucht (seine Tests, Tk, IDLE, pip,
  Debug-Symbole). Kompilierte Python-Dateien werden nicht mehr mitgeliefert; das Programm legt sie
  beim ersten Start in seinem Cache ab, der deshalb einmal ein paar Sekunden länger dauert.
- Das Windows-Setup installiert immer nach `%LOCALAPPDATA%\Programs\Rhinvoice`, und die
  Deinstallation entfernt dort nur die Teile, die es installiert hat. Eine Installation in einem
  anderen Ordner bleibt dort.

### Behoben
- Artikel zeigen und erfragen den Preis in der Währung der Firma zuerst: Euro für eine Firma in
  Deutschland oder Österreich, auch auf dem Handy, wo nur diese Spalte Platz hat.

## [0.7.0] – 2026-10-15

### Neu
- **Rhinvoice ohne Docker (Beta):** ein Setup für Windows 10/11 und eine Mac-App (macOS 12 oder
  neuer, Apple Silicon) mit eigenem Fenster und Symbol. Sie bringen die Datenbank und alles Übrige
  mit; PDFs druckt unter Windows Edge, auf dem Mac ein mitgelieferter Chromium. Die Daten liegen
  im eigenen Benutzerordner und bleiben beim Deinstallieren erhalten (ADR 0021). Die Setups sind
  noch nicht signiert: Windows und macOS fragen einmal nach, bevor sie sie öffnen.
- Updates im Programm: eine ruhige Karte unten in der Seitenleiste und der Dialog *Über
  Rhinvoice* melden eine neuere Version. Ohne Docker installiert sie ein Klick und startet das
  Programm neu; eine neue Version, die nicht startet, wird mit der Datenbank von vorher
  zurückgenommen (ADR 0022). Mit Docker zeigt die Karte die Befehle. Die Prüfung fragt einmal am
  Tag bei GitHub nach einer signierten `release.json` und lässt sich mit
  `RHINVOICE_UPDATE_CHECK=false` abschalten.
- Backup ohne Docker: *Einstellungen → Backup* wählt einen Ordner (OneDrive, Dropbox, iCloud
  Drive, Google Drive, ein Netzlaufwerk oder eine USB-Festplatte) und zeigt einmal den
  Wiederherstellungsschlüssel. Danach sichert das Programm wie der Backup-Container: täglich, nach
  dem Ausstellen oder Stornieren von Dokumenten und auf Wunsch, verschlüsselt mit restic, mit 7
  täglichen, 4 wöchentlichen, 12 monatlichen und allen jährlichen Backups. `--restore` spielt ein
  Backup zurück, auch auf einem neuen Computer (ADR 0023).
- Ein Weg zurück bei vergessenem Passwort: *Passwort vergessen?* auf der Anmeldeseite. Auf einem
  Server nennt sie die neuen Befehle `rhinvoice user list` und `rhinvoice user reset-password`; in
  der Installation ohne Docker legt sie einen einmaligen Code in den Datenordner und öffnet die
  Datei. Ein neues Passwort beendet auch die übrigen Anmeldungen des Kontos und eine Sperre nach
  Fehlversuchen (ADR 0024).

### Behoben
- Die Übersicht zeigt zuerst die Währung der Firma. Eine Firma in Deutschland oder Österreich
  sah Franken, sobald ein Dokument in CHF bestand, und vor ihrer ersten Rechnung.

## [0.6.2] – 2026-10-13

### Geändert
- Das Original-PDF einer aus einem früheren Programm übernommenen Rechnung wird auf die Breite
  eingepasst, ohne die Miniaturen des Browser-Betrachters (in Chromium-Browsern).

## [0.6.1] – 2026-10-13

### Behoben
- Der Backup-Container sichert sofort, nachdem er ein neues Repository angelegt hat. Bisher blieb ein
  Repository, das nach früheren erfolgreichen Backups entstand (anderes Ziel, anderer Zugriff auf
  dasselbe), bis zum nächsten täglichen Backup leer, während die Übersicht noch das letzte
  erfolgreiche zeigte.
- Ein Backup, das während des Anlegens des Repositorys angefordert wird, scheitert nicht mehr mit
  «config file already exists».

## [0.6.0] – 2026-10-13

### Neu
- Rechnungen abschreiben, die nicht mehr bezahlt werden: *Weitere Aktionen → Abschreiben …* auf einer
  offenen Rechnung, mit Datum, Grund und Notiz. Die Rechnung bleibt wie ausgestellt, der Kunde erhält
  nichts; sie ist nicht mehr offen, überfällig oder mahnbar und zählt nicht als bezahlt. Eine spätere
  Zahlung erfassen Sie wie gewohnt, eine irrtümliche Abschreibung nehmen Sie zurück. Auch aus einem
  früheren Programm übernommene Rechnungen lassen sich abschreiben.
- Die Rechnungsliste hat die Ansicht *Abgeschrieben* mit den Verlusten pro Jahr und Währung:
  abgeschrieben, später bezahlt, Verlust, netto und enthaltene Steuer. Jedes Land nennt sie und seine
  Steuerregel in den eigenen Worten (CH/FL Art. 41 MWSTG, DE § 17 UStG, AT § 16 UStG).

### Geändert
- Backups auf Google Drive sind mit eigener OAuth-Client-ID beschrieben, weil rclone seine gemeinsame
  im Lauf von 2026 abschaltet: die Schritte in der Google-Cloud-Konsole, der Umstieg eines bestehenden
  Backups und ein Wiederherstellungstest in einer zweiten Installation mit allen Befehlen.

## [0.5.6] – 2026-10-13

### Neu
- Impressum und Datenschutzerklärung auf rhinvoice.com, verlinkt von der Website, der Doku und der
  Anmeldeseite der öffentlichen Demo. Eigene Installationen zeigen sie nicht.

## [0.5.5] – 2026-10-13

### Neu
- Das Logo auf der Anmeldeseite führt zu rhinvoice.com, und die Leiste auf jeder Seite der
  öffentlichen Demo verlinkt die Website ebenfalls.

## [0.5.4] – 2026-10-13

### Neu
- Die Dokumentation unter [rhinvoice.com/docs](https://rhinvoice.com/docs/de/), auf Deutsch und
  Englisch: erste Schritte, die Regeln jedes Landes, Rechnungen, Umzug aus dem bisherigen Programm,
  Betrieb, häufige Fragen und diese Neuigkeiten. Funktionen, die nach der ersten öffentlichen
  Version dazugekommen sind, tragen den Hinweis «Ab Version …».
- Wie weitere Firmenländer dazukommen: ein Länderprofil pro Land, am Beispiel der Niederlande
  (Doku und Landingpage).

### Geändert
- Die Oberfläche verlinkt ihre Anleitungen (Backup, Installation, Importe) auf die Doku in ihrer
  Sprache statt auf Markdown-Dateien auf GitHub.

## [0.5.3] – 2026-10-13

### Behoben
- PDF-Fusszeile: Ein langer Handelsregistereintrag lief über den Seitenrand hinaus. Er steht jetzt
  mit einer Zeile pro kommagetrenntem Teil («Amtsgericht Kempten, HRB 12345»), und die Bezeichnung
  «Handelsregister» fällt weg, wenn der Eintrag sie schon nennt («Handelsregister des Kantons
  Zürich, …»).

## [0.5.2] – 2026-10-13

### Behoben
- Endet eine Sitzung, während die App offen ist (abgelaufen, anderswo abgemeldet oder durch das
  stündliche Zurücksetzen der Demo), führt das jetzt direkt zur Anmeldung, die den Grund nennt.
  Vorher zeigten Seiten «E-Mail-Adresse oder Passwort ist falsch.». Die API beantwortet solche
  Anfragen mit den Codes `session_expired` und `not_logged_in` statt `authentication_failed`; dieser
  Code gilt jetzt nur noch für falsche Anmeldedaten.

## [0.5.1] – 2026-10-13

### Geändert
- Die öffentliche Demo nimmt keine Dateien mehr an: Das Importieren von Kunden, Artikeln und
  Rechnungen ist dort abgeschaltet, und die Import-Seite erklärt, wie man es auf einer eigenen
  Installation ausprobiert. Anfragen an die Demo dürfen höchstens 2 MB gross sein.

## [0.5.0] – 2026-10-13

### Neu
- Alte Rechnungen lassen sich mit ihren Original-PDFs aus Ihrem bisherigen Programm übernehmen: eine
  Liste (CSV oder Excel) und der Ordner mit den PDF-Dateien, einzelne Dateien oder ZIP-Dateien. Jede
  wird zu einer gesperrten Rechnung mit Nummer, Datum, Kunde und Beträgen, ihr PDF gilt als die
  Rechnung; Mahnungen, Korrekturen und Kopien mit derselben Nummer bleiben als Anhänge erhalten.
  Kunden werden über Nummer oder Name gefunden, unbekannte werden angelegt und archiviert.
  Übernommene Rechnungen erscheinen in den Listen (markiert mit «Übernommen»), in der Suche, in der
  Dokumenthistorie des Kunden und im Umsatz, und offene können bezahlt werden. Der Nummernkreis für
  Rechnungen setzt hinter den übernommenen Nummern fort. Siehe docs/import.md und ADR 0019.
- Eine übernommene Rechnung ohne PDF erhält ihr PDF später auf ihrer Seite; weitere Dateien werden
  zu Anhängen.
- Deinstallieren: wie Container, Daten und Images entfernt werden (docs/install.md), und der Name
  der Installation in `.env` (`COMPOSE_PROJECT_NAME`).

## [0.4.3] – 2026-10-12

### Neu
- Kunden behalten das Datum, seit dem sie Kunden sind: Der Import liest es aus einer Spalte wie
  «Kunde seit», «Angelegt am» oder «Created» (14.03.2019, 2019-03-14, auch mit Uhrzeit), auch beim
  Aktualisieren bereits importierter Kunden. Die Kundenseite zeigt es neben der Nummer.
- Die Schweizer MWST-Sätze von 2011 bis 2017 (8 / 2.5 / 3.8 %): Artikellisten älterer Programme
  mit «8» als Satz lassen sich importieren, ebenso Dokumente mit einer Leistung in diesen Jahren.
- Artikeleinheiten wie «monatlich», «pro Monat», «jährlich» oder «wöchentlich».

## [0.4.2] – 2026-10-12

### Geändert
- Ein neues Logo: eine Rechnungsseite mit dem Rhein und seinen vier Ländern. Es ist das Favicon
  und das Symbol auf dem Startbildschirm von Smartphones und erscheint in der App, auf
  rhinvoice.com und in den Vorschaubildern.

## [0.4.1] – 2026-10-12

### Geändert
- Die öffentliche Demo nimmt Importe von höchstens 200 KB und 200 Zeilen an, damit sie sich nicht
  mit Datenmüll füllen lässt; die Import-Seite weist darauf hin. Eigene Installationen behalten
  ihre Grenzen (5 MB, 10'000 Zeilen).

## [0.4.0] – 2026-10-12

### Neu
- PDF-Ausgabe über Gotenberg mit einer Live-Papiervorschau im Editor; ausgestellte Dokumente
  behalten ihr erstes PDF (SHA-256).
- Swiss QR-Rechnung (QR-Referenz oder Creditor Reference) für die Schweiz und Liechtenstein,
  EPC-QR-Code (GiroCode) für Deutschland und Österreich sowie für Euro-Rechnungen aus der Schweiz
  und Liechtenstein an Kunden im EWR; die Pflichtangaben werden vor dem Ausstellen geprüft.
- Druckvorlagen (Klassisch, Modern, Schlicht) mit Position und Grösse des Logos, Schrift,
  Absenderzeile, Kontaktangaben, Positionsnummern und allen Bankkonten in der Fusszeile;
  ausgestellte Dokumente behalten das Layout vom Tag ihrer Ausstellung.
- Zahlungserinnerungen und Mahnungen in drei Stufen mit neuen Zahlungsfristen, optionalen Gebühren
  und Texten pro Sprache; das PDF fordert den offenen Betrag plus Gebühr.
- Import von Kunden und Artikeln aus CSV, XLSX und XLS mit Spaltenzuordnung, Testlauf, Umgang mit
  Duplikaten und gespeicherten Vorlagen.
- Backups mit restic in einem eigenen Container: täglich und nach dem Ausstellen, nach S3, SFTP,
  in einen lokalen Ordner oder über rclone nach Dropbox, Google Drive und weiteren Zielen; Stand in
  der Übersicht und in den Einstellungen, Wiederherstellen mit `make restore`.
- Einrichtungsassistent beim ersten Start (Land, Firma) und eine Checkliste zur Einrichtung in der
  Übersicht.
- Ein Hinweis im Editor, wenn einem Geschäftskunden in der EU die USt-IdNr. bzw. UID für das
  Reverse-Charge-Verfahren fehlt.
- E-Rechnungen: Jede ausgestellte Rechnung und Stornorechnung enthält in ihrem PDF eine ZUGFeRD- /
  Factur-X-Rechnung (EN 16931), für alle Länder und in der Druckvorlage abschaltbar; XRechnung 3.0
  zum Herunterladen für deutsche Behörden; die Rechnung zeigt an, was für das eine oder andere
  fehlt. In CI geprüft mit dem KoSIT-Validator und Mustang.

- Demodaten für eine Testinstallation: `rhinvoice demo` (oder `make demo`) legt Kunden, Artikel
  und Rechnungen, Zahlungen und Angebote aus rund 21 Monaten an.

- Die App startet nicht (und migriert nicht) auf einer Datenbank, die von einer neueren Version
  eingerichtet wurde, und sagt in einer Meldung, was zu tun ist, statt später bei einzelnen Aktionen
  zu scheitern.
- Wiederkehrende Rechnungen: Pläne, die jeden Monat, jedes Quartal, Halbjahr oder Jahr eine
  Rechnung schreiben, als Entwurf, ausgestellt oder ausgestellt und per E-Mail versendet, mit dem
  abgedeckten Zeitraum als Leistungszeitraum. Der Webserver schreibt sie selbst (jeden Zeitraum
  einmal, verpasste Zeiträume werden nachgeholt); `rhinvoice recurring` erledigt es sofort. Eine
  ausgestellte Rechnung lässt sich zu einer wiederkehrenden machen.
- Versand per E-Mail: Rechnungen, Angebote, Gutschriften und Mahnungen gehen mit ihrem PDF (und auf
  Wunsch der XRechnung) direkt aus Rhinvoice über den eigenen Mailserver der Firma (SMTP), der
  unter Einstellungen → E-Mail mit einer Testmail eingerichtet wird. Vorlagen pro Art und Sprache
  mit Platzhaltern (neu: `{firma}`); jede E-Mail wird im Verlauf des Dokuments vermerkt. Lehnt der
  Server eine E-Mail ab, wird seine Antwort angezeigt.
- Waren und Dienstleistungen: Artikel und Positionen geben an, was sie liefern. Waren an
  Unternehmen in der EU mit USt-IdNr. bzw. UID sind steuerfreie innergemeinschaftliche Lieferungen
  (E-Rechnungs-Kategorie K mit dem Lieferort), Waren, die das MWST- bzw. USt.-Gebiet verlassen,
  sind steuerfreie Ausfuhrlieferungen, auch an Privatkunden; jeweils mit eigenem Hinweis, auch auf
  gemischten Rechnungen. Der Editor erinnert an den Ausfuhr- bzw. Gelangensnachweis.

- Ein Sprachmenü oben rechts (auch auf der Anmeldeseite): Deutsch (Schweiz, Deutschland,
  Österreich) oder English, gespeichert pro Browser. Version, Lizenz und Links unter «Über
  Rhinvoice» im Kontomenü und unten in der Seitenleiste.

- Länderprofile: Alles, was sich zwischen der Schweiz, Liechtenstein, Deutschland und Österreich
  unterscheidet (Steuerrecht, Sätze, Hinweise, Pflichtangaben, Zahlungscodes, Begriffe), steht in
  einem Profil pro Land, das die Oberfläche über die API liest. Wie man ein Land hinzufügt,
  beschreibt `docs/adding-a-country.md`.

- Demomodus (`RHINVOICE_DEMO`) für eine öffentliche Demo: Die Daten werden jede Stunde
  zurückgesetzt, die Anmeldeseite meldet mit einem Klick an, was Besucher aussperren oder E-Mails
  versenden würde, wird abgelehnt, und Anmeldungen und Änderungen sind in ihrer Häufigkeit
  begrenzt. `deploy/demo/` betreibt die Schweiz, Deutschland und Österreich nebeneinander hinter
  Caddy, vom Internet abgeschottet.
- Höchstens zwei Passwortprüfungen (argon2, je 64 MiB) laufen gleichzeitig; viele Anmeldungen auf
  einmal warten, statt den Arbeitsspeicher zu erschöpfen.

### Behoben
- Die Übersicht behielt oben eine leere Lücke, nachdem die Checkliste ausgeblendet war.
- Der Import las einen Satz von 13 % als den österreichischen Satz von 10 %; die Sätze werden jetzt
  nach dem Land der Firma gelesen (13 % ist ein eigener Satz Österreichs, 16 % und 5 % sind deutsche
  Sätze von 2020). Ein Satz, den es im Land nie gab (z. B. 19 % für eine Schweizer Firma), wird
  gemeldet, statt als Normalsatz übernommen zu werden.
- Deutsche Dokumente drucken «Ihre USt-IdNr.» statt «Ihre UID»; die Steuer heisst überall «USt.».
- Der Einrichtungsassistent zeigt die aktuell gültigen Steuersätze statt eines festen Texts.
- Die Rappenrundung auf 5 Rappen und die QR-IBAN werden nur dort angeboten, wo sie gelten
  (Schweiz, Liechtenstein).
- Das Bezahlen oder Stornieren von Rechnungen, die eine frühere Version ausgestellt hatte, schlug
  mit einem Konflikt fehl.
- Stornorechnungen ohne Steuer schrieben ein Steuertotal von «-0.00» in ihre E-Rechnung, das
  Mustang ablehnt (BR-CO-14).
- Die Schaltfläche der Artikelliste hiess «Neuer Kunde».

### Geändert
- Rhinvoice steht unter der GNU Affero General Public License v3.0 oder später; Beiträge erfolgen
  unter einer Contributor License Agreement. Das Projekt liegt unter `github.com/rhinvoice/rhinvoice`
  und seine Images unter `ghcr.io/rhinvoice/rhinvoice`.
- Die Übersicht ist ein Cockpit: Umsatz dieses Jahres gegenüber dem Vorjahr mit Trendlinie, offene
  und überfällige Beträge, offene Angebote mit Annahmequote, offene Rechnungen nach Alter, die am
  längsten überfälligen, die besten Kunden, die erwarteten Zahlungen pro Woche und die letzten
  Aktivitäten, pro Währung.
- Die Architecture Decision Records sind auf Englisch geschrieben.
- Alle PDFs sind PDF/A-3b, erzeugt aus der Ausgabe von Chromium, ohne Seiten, Schriften oder Tags
  zu verändern.

## [0.3.0] – 2026-10-11

Erste Vorschauversion.

### Neu
- Angebote, Rechnungen und Stornorechnungen: erstellen, bearbeiten, ausstellen, als bezahlt
  markieren (auch teilweise), Zahlungen entfernen, stornieren, duplizieren, ein Angebot in eine
  Rechnung umwandeln.
- Berechnung mit Positions- und Gesamtrabatt, Netto- oder Bruttopreisen, Steuer pro Satz und
  Schweizer Rappenrundung auf 5 Rappen; datierte Steuersätze für die Schweiz, Liechtenstein,
  Deutschland und Österreich; automatische Steuerbehandlung (Inland, Reverse Charge, Export,
  Kleinunternehmer, steuerbefreit) mit protokolliertem manuellem Override.
- Nummern werden beim Ausstellen vergeben, ohne Lücken; ausgestellte Dokumente sind unveränderlich
  (auch durch die Datenbank erzwungen), Korrekturen nur per Storno.
- Rechnungs- und Angebotslisten mit Ansichten (offen, überfällig, bezahlt …) und Volltextsuche;
  Übersicht mit offenen, überfälligen und bezahlten Beträgen, Monatsumsatz und letzten Aktivitäten.
- Kunden und Artikel mit Suche, Archiv und Dokumenthistorie; Firma, Logo, Bankkonten
  (IBAN/QR-IBAN) und Nummernkreise in den Einstellungen.
- Anmeldung mit optionaler Zwei-Faktor-Authentifizierung, Tastenkürzel, Befehlspalette, Hell- und
  Dunkelmodus, Deutsch (CH/DE/AT) und Englisch.

### Noch nicht enthalten
- PDF-Ausgabe, Swiss QR-Rechnung und EPC-QR, E-Rechnungen, Import, Backup, Einrichtungsassistent.
