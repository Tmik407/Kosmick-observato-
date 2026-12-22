# OPERATION X-5 — etapa 115: koordinace jednotek

Status: návrhová specifikace; zdrojová implementace čeká na pracovní ZIP po etapě 114.
Datum: 22. 12. 2026

## Cíl
Navrhnout bezpečný, modulární základ koordinace pěchoty a obrněných jednotek. Etapa nesmí měnit ani nahrazovat systémy dokončené v etapách 1–114.

## Rozsah
1. **Velitelský prvek a rozkazy**
   - Jednotka může přijmout rozkaz od přiřazeného velitele nebo oprávněného hráčského rozhraní.
   - Rozkaz nese identifikátor, typ, cíl, prioritu a stav (nový, přijatý, prováděný, dokončený, zrušený).
   - Opakované doručení stejného identifikátoru nesmí vytvořit duplicitní vykonání.

2. **Koordinace pěchoty a vozidel**
   - Koordinační vrstva pouze distribuuje záměr a stav; nepřebírá pohyb, navigaci, balistiku ani vlastní bojovou logiku.
   - Vozidla a pěší družstva potvrzují přijetí a hlásí změny stavu.
   - Nezpůsobilá nebo zničená jednotka rozkaz odmítne s důvodem.

3. **Ztráta velitele**
   - Při ztrátě velitele se rozkazy označí jako vyžadující nové potvrzení.
   - Následník se vybírá pouze z platných, živých a oprávněných členů velitelské struktury.
   - Pokud následník neexistuje, jednotka přejde do definovaného bezpečného stavu a čeká na nový rozkaz; nesmí si domýšlet útočný cíl.

4. **Formace**
   - Formace je samostatný požadavek s typem, referenčním bodem a rozestupy.
   - Koordinační vrstva předá požadavek existujícímu pohybovému systému.
   - Pokud pohybový systém není dostupný nebo potvrdí neproveditelnost, požadavek se označí jako neúspěšný; nesmí předstírat změnu formace.

5. **Vyhodnocení**
   - Zaznamenat čas přijetí, potvrzení, zahájení, dokončení/odmítnutí a důvod.
   - Reportovací komponenta z etapy 113/114 zůstává jediným vlastníkem závěrečného reportu; etapa 115 jí poskytne události přes rozhraní, nikoli duplicitní statistický systém.

## Návrh technických rozhraní
Konkrétní názvy a signatury se musí přizpůsobit skutečnému kódu v archivu po etapě 114; níže jde o koncept, nikoli hotové C++ deklarace.

- FO5UnitOrder: identifikátor, typ, cíl, priorita, stav.
- UO5UnitCoordinationComponent: příjem, validace, distribuce a životní cyklus rozkazu.
- OnOrderStateChanged: událost změny stavu rozkazu.
- OnCommanderUnavailable: událost ztráty velitele.
- FO5FormationRequest: typ formace, referenční bod a rozestupy.

## Akceptační kritéria
- Rozkaz se stejným ID se nevykoná dvakrát.
- Neplatný příjemce nebo neplatný cíl je odmítnut s vysvětlením.
- Ztráta velitele nezpůsobí automatický útok na nový, neověřený cíl.
- Neexistující následník vede do čekacího stavu.
- Koordinační vrstva nevolá přímo interní funkce navigace či balistiky; používá veřejná rozhraní příslušných komponent.
- Události se bezpečně odpojí při ukončení životního cyklu komponent.
- Události lze předat reportovacímu systému bez duplicitních statistik.

## Testovací plán (statický a později UE5)
- Validace duplicitních a neplatných ID rozkazů.
- Přijetí/odmítnutí rozkazu pěší jednotkou a vozidlem.
- Ztráta velitele s platným následníkem i bez něj.
- Formace při dostupném a nedostupném pohybovém rozhraní.
- Odpojení delegátů při EndPlay.
- Integrační test v jedné testovací misi.

## Co není touto etapou potvrzeno
- Žádný C++ kód nebyl v této dokumentační etapě přidán.
- Nebyla provedena kompilace UE5 ani runtime zkouška.
- Funkčnost koordinace není potvrzena, dokud nebude implementována a otestována nad archivem po etapě 114.

## Závislost / další krok
Pro skutečnou implementaci je nutný aktuální ZIP projektu po etapě 114 (720 souborů). Po jeho načtení se ověří skutečná architektura, názvy komponent, API a návaznosti; teprve poté se doplní C++ zdrojové soubory a aktualizují manifest, changelog a testy.
