# Bestzeit-Algorithmus

Implementierung: `backend/app/analysis/best_efforts.py` (reine Funktionen, `ALGORITHM_VERSION = 1`).

## Einheiten und Definition

- Zeit in Sekunden, Distanz in Metern. Ziele: 1000, 5000, 10000, 20000 m.
- **Zeit = verstrichene Zeit** zwischen Start und Ende des Abschnitts (inklusive Pausen/Stillstand).
- Pace = Zeit / Distanz in s/km, angezeigt als `m:ss min/km`.
- Rundung: intern Millisekunden (`duration_ms`); Anzeige auf ganze Sekunden (kaufmännisch). Pace wird aus der ungerundeten Zeit berechnet und dann gerundet.

## Ablauf

1. **Bereinigung** (`resolve_track`): Punkte ohne gültige Zeit, doppelte/zurückspringende Zeitstempel und nicht-endliche Werte werden verworfen; kumulierte Distanz wird monoton gemacht. Ist kumulierte Distanz bei ≥ 80 % der Punkte vorhanden, wird sie verwendet (Modus `recorded`); sonst, bei ausreichend Koordinaten, die Haversine-Summe (Modus `haversine`, Erdradius 6 371 008,8 m). Sonst: keine Bestzeit.
2. **Sprungerkennung** (`split_sections`): Segmente mit > 12,5 m/s gelten als GPS-/Datensprung. Die Reihe wird dort in Abschnitte geteilt; Fenster dürfen keinen Sprung überspannen. Im `recorded`-Modus geht die übersprungene Strecke konservativ verloren.
3. **Gleitendes Distanzfenster**: Für jeden Startpunkt (Vertex) und jeden Endpunkt wird die Zeit am Punkt „Distanz + Ziel" bzw. „Distanz − Ziel" **linear interpoliert**, damit genau die Zieldistanz erreicht wird. Beim Stillstand (Distanzplateau) wird der Start so spät, das Ende so früh wie möglich gesetzt.
4. Das Minimum je Ziel pro Aktivität wird als `best_efforts` gespeichert; die Bestzeit im Zeitraum ist das Minimum über alle Aktivitäten (bei Gleichstand die neuere).

## Grenzen

- Aktivitäten kürzer als die Zieldistanz oder ohne ausreichende Trackdaten liefern für diese Distanz keine Bestzeit.
- Kein Glätten von GPS-Rauschen; Haversine unterschätzt Kurven/Höhenmeter.
- Zeiträume (365 Tage, Vorjahr) sind UTC-basiert.
- Ändert sich der Algorithmus, wird `ALGORITHM_VERSION` erhöht.
