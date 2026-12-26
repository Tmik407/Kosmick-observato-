# INTERMAGNET – historický archiv X-5

Tento adresář uchovává minutová pozemní měření stanic **NGK, BEL a HLP** z INTERMAGNET HAPI.

## Struktura

Záznamy jsou ukládány do denních souborů JSON Lines podle UTC:

`YYYY/MM/DD.jsonl`

Každý řádek představuje jedno měření jedné stanice a obsahuje:
- `time` – čas měření v UTC,
- `station` – kód stanice,
- `H`, `D`, `Z` – složky vektorového magnetického pole,
- `F` – celková intenzita magnetického pole.

## Pravidla archivace

- Sběr běží v desetiminutovém intervalu.
- Archivní skript při každém běhu zpracuje překrývající se šestihodinové okno živého snapshotu.
- Klíčem deduplikace je dvojice `station + time`; opakované běhy nevytvářejí duplicitní měření.
- Soubory jsou řazeny chronologicky a archiv se průběžně doplňuje.
- Archivují se pouze provozní stanice X-5 NGK, BEL a HLP. HRB zůstává mimo tento archiv.
- Časové členění je UTC; převod na český čas se provádí až při zobrazování.

## Omezení počátečního naplnění

První běh doplní pouze data dostupná v aktuálním živém snapshotu (nejvýše posledních přibližně šest hodin). Starší historii nelze z tohoto krátkého snapshotu zpětně rekonstruovat; pro ni by byl potřeba samostatný historický export od poskytovatele.
