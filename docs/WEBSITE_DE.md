# System Design Case Studies

Eine Architektur wird überprüfbar, wenn sie ihre Annahmen offenlegt. Welche
Last muss das System bewältigen? Ab welchem Punkt ist eine Warteschlange
dauerhaft überlastet? Was sieht ein Nutzer, wenn die Daten, die für eine
Zugriffsentscheidung nötig sind, ausfallen? System Design Case Studies richtet
sich an Entwicklerinnen und Entwickler, die solche Fragen in Architekturgesprächen
und Design-Reviews nachvollziehbar beantworten möchten.

Die Sammlung umfasst fünf eigenständige Entwürfe mit fiktiven Lastprofilen.
Jeder Entwurf verbindet Anforderungen, Datenmodell und Schnittstellen mit
Kapazitätsrechnung, Architektur- und Sequenzdiagramm, einem ADR und einer
Ausfallmatrix. Ausführbar sind die Berechnung und die Prüfwerkzeuge. Die
beschriebenen Dienste wurden für diese Fallstudien nicht bereitgestellt.
Durchsatzwerte, Kosten und Wiederherstellungsziele sind Modellannahmen und
abgeleitete Schätzungen. [Fallstudienindex](CASE_STUDY_INDEX.md)

## Fünf Entwürfe und ihre Grenzen

| Fallstudie | Ergebnis des Modells | Architekturentscheidung und Ausfallgrenze |
| --- | --- | --- |
| Survey Tile Object Store | 103,68 TB logische Nutzdaten, 311,04 TB mit drei Kopien, 388,8 TB bei 80 % Füllgrad. | Unveränderliche Versionen werden nach drei dauerhaften Zonenkopien und einem Metadaten-Commit sichtbar. Bei einem Zonenausfall bleiben berechtigte Lesezugriffe möglich, sofern Metadatenquorum und intakte Kopien erreichbar sind. Neue Commits warten auf die fehlende Platzierung. |
| Calibration Report Work Queue | 160 Verarbeitungsversuche/s bei 32 Slots. Eine Lastspitze baut 4.560 Versuchseinheiten auf, die danach in rund 63 Sekunden abgebaut werden. | Eine transaktionale Outbox koppelt Auftragsannahme und Versandabsicht. Der Broker kann mehrfach zustellen. Die Datenbanktransaktion und die aktuelle Verarbeitungsberechtigung begrenzen die Veröffentlichung auf ein logisches Ergebnis je Auftrag. |
| Trailwork Activity Feed | 400 Lesezugriffe/s an der Spitze und 80 frische Kandidatenlisten/s bei 80 % effektiver Cache-Trefferrate. | Gewöhnliche Beiträge erzeugen Inbox-Zeiger vorab. Beiträge von Autoren mit sehr großer Reichweite werden erst beim Lesen zugemischt. Der Primärspeicher bleibt für Sichtbarkeit und Widerruf maßgeblich. |
| Workshop Maintenance Sessions | 16 parallele Passwortprüfungen für den modellierten Anmelde-Peak bei 65 % Zielauslastung. | Ein begrenzter Hashing-Pool entkoppelt Anmeldungen von laufenden Sitzungsprüfungen. Servergespeicherte Sitzungen und Berechtigungen werden im maßgeblichen Datenbestand geprüft. Bei dessen Ausfall bleiben geschützte Routen geschlossen. |
| Map Tile API Admission Control | 45.000 Zulassungsversuche/s an der Spitze. Die Auslegung mit sechs Shards kommt bei der angenommenen Schieflast auf 8.550/s am stärksten belasteten Shard. | Koordinierte Token-Buckets prüfen Mandanten- und Benutzergrenzen atomar. Nur Zugriffe auf bereits zwischengespeicherte öffentliche Inhalte dürfen einen begrenzten Ausweichpfad nutzen. Exporte warten auf bestätigte Zählerautorität. |

Die Maße beantworten unterschiedliche Fragen. Speicher in TB beschreibt einen
Bestand. MB/s beschreibt laufenden Datentransfer. Die mittlere Zahl belegter
Slots ergibt sich erst aus einer Rate und der mittleren Belegungsdauer. Ein
Zeitfenster für den Wiederanlauf sagt wiederum wenig darüber aus, wann ein
entstandener Rückstau vollständig abgearbeitet ist.

## Trailwork Activity Feed Schritt für Schritt

Im Modell rufen 216.000 aktive Leserinnen und Leser jeweils 40 Seiten pro Tag
ab. Die 8,64 Millionen Seitenaufrufe und 432.000 Veröffentlichungen werden durch
86.400 Sekunden geteilt. Daraus folgen im Mittel **100 Lesezugriffe/s** und
**5 Veröffentlichungen/s**. Mit dem angenommenen Faktor vier ergeben sich
**400 beziehungsweise 20/s** in der Spitze. Das Verhältnis im Mittel ist 20:1.

Der Cache speichert Kandidatenzeiger zur Zusammenstellung einer Seite. Eine
effektive Trefferquote von 80 % gilt über alle Seitenaufrufe, einschließlich
Fortsetzungsseiten, die den Cache für die erste Seite umgehen. Bei 400
Lesezugriffen/s braucht der Ursprung folglich `400 × (1 − 0,8) = 80` frische
Kandidatenlisten/s. Eine Reserve von 50 % erhöht die Auslegung auf **120/s**.
Bei 70 % Treffern entstehen bereits **120/s** ohne Reserve. Setzt man 70 % als
normalen Planungswert an, ergibt sich mit Reserve ein Bedarf von **180/s**.
Die Modellprüfung lehnt diese Annahme mit dem unveränderten Budget von 120/s
ab. Der gesonderte Pfad für die Berechtigungsprüfung bleibt auch bei einem
Treffer erforderlich. Bei bis zu 60 Kandidaten je Seite sind im Peak bis zu
24.000 Kandidatenschlüssel/s zu prüfen.

Für 95 % der Beiträge nimmt das Modell gewöhnliche Autoren mit durchschnittlich
120 berechtigten Empfängern an. Bei 20 Veröffentlichungen/s entsteht so im
hybriden Entwurf `20 × 0,95 × 120 = 2.280` Inbox-Einträge/s. Die anderen 5 %
haben im Mittel 30.000 Empfänger und werden erst bei einem Lesezugriff
zugemischt. Eine reine Vorabberechnung für alle Beiträge müsste
`20 × (0,95 × 120 + 0,05 × 30.000) = 32.280` Einträge/s schreiben. Das
verschiebt den Engpass von der Seitenzusammenstellung auf den Schreibpfad.
Der hybride Entwurf braucht mit Reserve 3.420 Einträge/s. Die reine
Vorabberechnung würde bei gleicher Reserve 48.420/s verlangen.

Für kanonische Beiträge ergeben 432.000 Einträge/Tag × 30 Tage × 1.200 Byte
× drei Kopien **46,656 GB**. Für Inbox-Zeiger ergeben 570 Einträge/s ×
86.400 Sekunden × sieben Tage × 64 Byte × drei Kopien **66,189312 GB**.
Die Rechnung verwendet dezimale GB und lässt beispielsweise Indizes,
Replikationsprotokolle und Allokator-Overhead außen vor.

Die gespeicherten Zeiger entscheiden nie allein über die Sichtbarkeit. Der
Feed prüft Mitgliedschaft, aktiven Follow-Zeitraum, Zielgruppe und Löschstatus
im maßgeblichen Primärspeicher. Nach einem Widerruf begonnene
Berechtigungsprüfungen dürfen den betreffenden Beitrag nicht mehr durchlassen.
Ist die Prüfung nicht möglich, werden veraltete Cache-Daten nicht als
Berechtigungsbeleg benutzt.

Ein signierter Cursor bindet die Fortsetzung an den anfragenden Nutzer und
merkt sich die obere Sortiergrenze sowie den zuletzt geprüften Schlüssel
`(created_at, id)`. Die Sortierung bleibt bei gleichen Zeitstempeln durch
die ID eindeutig. Die Seite liefert bis zu 20 sichtbare Einträge und prüft
höchstens 60 Kandidaten. Weil Sichtbarkeit erneut geprüft wird, kann die
Seite kurz ausfallen. Ein verspätet in der Projektion eingetroffener Zeiger
oberhalb einer bereits passierten Grenze kann erst beim Aktualisieren
erscheinen. Ein Cursor hält daher eine Traversierungsposition und bindet
die Seitennavigation, ohne einen unveränderlichen Datenbank-Snapshot
vorzutäuschen. [Feed-Fallstudie mit ADR und Ausfallmatrix](../case-studies/feed/README.md)

## Nachrechnen und prüfen

Die JSON-Szenarien halten Werte, Einheiten, Formeln, erwartete Ergebnisse und
fachliche Nebenbedingungen zusammen. Der Python-Rechner normalisiert Einheiten,
wertet einen begrenzten Formelausdruck aus und rechnet exakt mit rationalen
Zahlen. Er prüft beispielsweise die Einheit eines Ergebnisses und weist
eine Queue ohne positive Abbaurate nach der Spitze zurück. Liest man die
Ausgabe als JSON, bleiben Formel, Einheiten und exakter Wert für den
Design-Review nachvollziehbar.

```sh
python -B -m studies calculate feed
python -B -m studies calculate feed --json
python -B -m studies validate
python -B -m unittest discover -s tests
npm ci
npm run verify:diagrams
```

Die Berechnungen verwenden die Standardbibliothek von CPython 3.13.
Die Diagrammprüfung installiert ihre Entwicklungsabhängigkeiten aus
dem npm-Lockfile und verwendet den echten Mermaid-Parser für die
Architektur- und Sequenzdiagramme. Eine absichtlich ungültige Diagrammprobe
soll abgelehnt werden. Weitere Prüfungen beziehen sich auf Szenarien,
Fallstudienabschnitte, ADR-Verweise und lokale Links. Ein geparstes Diagramm
belegt seine syntaktische Gültigkeit. Ein Modelltest belegt die Rechnung
unter den formulierten Annahmen. Verteiltes Laufzeitverhalten, p95-Latenz,
Verfügbarkeit und Geschwindigkeit beim Wiederanlauf brauchen eigene
Experimente. [Rechenmethode](SIZING_METHODOLOGY.md) · [Prüfanleitung](TESTING.md)

## Entscheidungen mit Kosten und Risiken verbinden

Die direkte Replikation im Speicherentwurf erleichtert Lesen und
Reparatur. Unter den Modellannahmen dauert das Kopieren eines vollständigen
Replikatsatzes bei 150 MB/s etwa acht Tage. Eine Kopie in einem Tag
bräuchte mindestens 1.200 MB/s. Falls dieses Ziel wichtiger ist als
zusätzlicher Netzwerkaufwand, ändert sich die Kapazitätsentscheidung.
Bei der Queue sind 32 dauerhaft reservierte Slots auf rund 1.658,88 USD
pro 30 Tage modelliert. 50 Slots mit Reserve für die Lastspitze kämen
auf 2.592 USD. Hinter beiden Beträgen stehen hypothetische Einheitspreise.
Datenbank, Broker, Netzwerk und Betrieb bleiben eigene Kostenpositionen.

Im Feed reduziert die Hybridstrategie die Schreiblast und macht die
Leseassemblierung und ihre Berechtigungsgrenze wichtiger. Die
serverseitigen Sitzungen erleichtern eine unmittelbar wirksame Sperre
und machen die maßgebliche Datenbank zum notwendigen Teil jedes
geschützten Zugriffs. Beim Ratenlimit sorgt ein strikt bestätigter Zähler
für eine klarere Grenze und kostet Verfügbarkeit im unklaren Failover.
Diese Beziehungen bestimmen, welches Experiment vor einer Umsetzung
den größten Erkenntnisgewinn bringt.

Für eine technische Verteidigung bietet sich eine einfache Reihenfolge an.
Leite zunächst aus der Last eine überprüfbare Zahl ab. Erkläre danach,
welche Komponente die wichtigste Entscheidung trifft und was bei ihrem
Ausfall noch sicher möglich ist. Vergleiche zum Schluss eine Alternative
und benenne die Messung oder Anforderung, die den Entwurf ändern würde.
Die Bewertungsmatrix dient der strukturierten Diskussion. Die Zahlen
der Fallstudien sind Modellrechnungen, und es liegen keine Ergebnisse einer
unabhängigen Humanbewertung dieser Entwürfe vor. [Bewertungsmatrix für Design-Reviews](DESIGN_REVIEW_RUBRIC.md)
