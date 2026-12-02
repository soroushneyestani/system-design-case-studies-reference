# LinkedIn-Entwurf

Was passiert mit einem Feed, wenn die Cache-Trefferrate von 80 auf 70 Prozent
sinkt? Bei 400 Lesezugriffen pro Sekunde steigt der modellierte Bedarf von
80 auf 120 neue Kandidatenlisten pro Sekunde. Damit ist das geplante Budget
schon ohne Reserve ausgeschöpft. Die ausführbare Prüfung weist deshalb eine
Auslegung mit 70 Prozent Treffern und unverändertem Budget zurück.

System Design Case Studies enthält fünf eigenständige Architekturstudien
zu Objektspeicher, Auftragswarteschlange, Aktivitäts-Feed, Authentifizierung
und Ratenbegrenzung. Jede Studie verbindet ein fiktives Lastprofil mit
Kapazitätsrechnung, Schnittstellen, Mermaid-Diagrammen, Entscheidungen und
konkreten Ausfallfolgen.

Am Feed lässt sich auch der Schreibpfad vergleichen. Das Modell ergibt
2.280 Inbox-Einträge pro Sekunde in der Spitze mit Hybrid-Fan-out gegenüber
32.280 bei vollständiger Vorabberechnung. Die Sichtbarkeit jedes Beitrags
bleibt eine eigene Prüfung im maßgeblichen Datenbestand.

Die Python-Modelle machen Annahmen und Einheiten nachrechenbar. Die
Fallstudien sind eine Grundlage für Design-Reviews und technische Gespräche.
Die Zahlen stammen aus synthetischen Modellen und bilden keine gemessenen
Produktionswerte ab.

#SystemDesign #SoftwareArchitektur #DistributedSystems #Python #Engineering
