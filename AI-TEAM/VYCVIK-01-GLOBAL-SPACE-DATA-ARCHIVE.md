# X-5 AI COMMAND CENTER – výcvik 01
## Společná revize GLOBAL SPACE DATA ARCHIVE

**Datum revize:** 2026-12-07  
**Rozsah:** pouze čtení veřejného repozitáře a statická kontrola zdrojových souborů  
**Větev:** `x5-ai-command-center-foundation`  
**Produkční změny:** žádné  
**Runtime testy:** v této revizi nebyly spuštěny; závěry níže jsou statická kontrola kódu a existujících reportů.

## 1. Souhrn pro vlastníka

Archiv má funkční základní strukturu: denní UTC soubory, index podporující více souborů pro jeden den, kontrolu integrity, audit kvality a bezpečný výchozí režim backfillu `dry-run`.

V posledním uloženém reportu kvality (vytvořen 2026-12-07 01:09:11 UTC) bylo evidováno:
- 50 dní a 97 330 vzorků,
- 6 vyhodnocených zdrojů,
- 0 neplatných vzorků,
- 0 přesných duplicit podle definice zdroj + UTC čas + celý objekt values,
- odhadované mezery u noaa-mag: 3 mezery / 710 chybějících minutových slotů / 94,83 %,
- odhadované mezery u noaa-wind: 3 mezery / 713 chybějících minutových slotů / 94,81 %,
- ostatní zdroje s nastavenou kadencí vykázaly 100 % v rámci vyhodnoceného okna.

Tato čísla jsou odhady v rámci archivovaného časového rozsahu, nikoli důkaz úplnosti poskytovatelova historického archivu. Report je navíc časově starý vůči času této revize; nelze jej vydávat za aktuální živý stav.

## 2. Výstupy odborných rolí

### Agent 01 – Vývojář X-5
**Pozitivní zjištění**
- Zápis snapshotů v collectoru používá dočasný soubor a atomické přejmenování.
- Backfill standardně pracuje v režimu dry-run; přidání dat vyžaduje explicitní `--apply`.
- Vícedílné denní soubory jsou podporovány přes pole `files` v indexu.
- Existující řádky se při backfillu nemažou; přesné shody se přeskočí.

**Riziko / doporučení**
- Před případným `--apply` je nutné rozdělit časové řady podle skutečného identifikátoru měřicího produktu/satelitu, nikoli pouze podle obecného zdroje. Viz datový specialista.
- Po každé změně archivního schématu musí následovat validační a regresní testy.

### Agent 02 – Vědecký analytik
**Pozitivní zjištění**
- Audit uvádí kadence v sekundách a výslovně označuje úplnost jako odhad.
- Zdroje bez známé kadence nejsou automaticky penalizovány za mezery.
- Kyoto Dst, Kp a NOAA RTSW jsou v archivu vedeny jako odlišné zdroje.

**Riziko / doporučení**
- U NOAA MAG a WIND se v `values.source` vyskytují různé platformy (např. ACE, SOLAR1, IMAP). Tyto proudy nelze bez dalšího považovat za jedinou pravidelnou minutovou řadu.
- Vědecké grafy a odhady úplnosti musí zachovat identitu platformy a uvádět, zda jde o měření, nowcast nebo jiný datový produkt.

### Agent 03 – Datový specialista
**Hlavní zjištění**
- `archive_quality_audit.py` seskupuje časové značky pouze podle `row["source"]`.
- `backfill_global_space_archive.py` používá stejný princip: `read_archive()` vytváří skupiny pouze podle zdroje a `missing_intervals()` pracuje s unikátními časovými značkami bez rozlišení platformy.
- V archivních záznamech NOAA MAG/WIND je přitom vnořený identifikátor platformy v `values.source`. Například ve stejném časovém úseku jsou současně záznamy ACE, SOLAR1 a IMAP.

**Dopad**
- Smíšením platforem mohou být mezery jedné platformy zakryty záznamem jiné platformy.
- Odhad 94,8 % a počet tří mezer proto nelze považovat za spolehlivou úplnost každé jednotlivé platformy.
- Backfill může vynechat skutečné mezery jedné platformy nebo vytvořit plán založený na nesprávné časové ose.

**Doporučení**
1. Definovat stabilní klíč řady: minimálně `(source, values.source)`; pro GOES navíc `satellite + energy`.
2. Upravit audit tak, aby počítal kadenci, mezery a úplnost po jednotlivých řadách.
3. Upravit plán backfillu tak, aby vyhledával mezery po jednotlivých řadách a přijímal pouze odpovídající platformu.
4. Zachovat původní řádky a schéma kompatibilním způsobem; migraci dat neprovádět bez samostatného schválení vlastníkem.
5. Přidat testy, kde jedna platforma má chybějící minutu, ale druhá platforma v témže čase data má. Test musí potvrdit, že mezera první platformy zůstane detekována.

### Agent 04 – Tester a kontrolor kvality
**Pozitivní zjištění**
- Existují testy pro rozpoznání vícedílných dat, doplnění mezer, normalizaci NOAA/GFZ, ochranu existujících řádků a kontrolu přesných duplicit.
- Validator kontroluje index, soubory, UTC časové značky, počty vzorků a duplicitní vzorky uvnitř dne.

**Nedostatky testovacího procesu**
- V kontrolovaném workflow `.github/workflows/global-space-data-archive.yml` není krok, který by spouštěl testovací sadu.
- V push filtrech workflow je uveden `tests/test_archive_backfill.py`, ale nejsou tam všechny relevantní testy; samotný výskyt souboru ve filtru však testy nespouští.
- Statická revize není náhradou za běh testů. V této výcvikové etapě nebyly runtime testy provedeny.

**Doporučené testy**
- stejný čas pro ACE, SOLAR1 a IMAP s chybějícím vzorkem pouze u jedné platformy;
- dva GOES energetické kanály se stejnou časovou značkou;
- vícedílný denní soubor s duplicitou přes hranici dvou částí;
- neobjektový řádek v JSON a poškozený JSON soubor;
- chybějící indexový soubor a nesoulad indexu s latest-status;
- backfill dry-run nesmí měnit žádný soubor;
- apply musí být idempotentní a nesmí odstranit ani přepsat existující vzorky.

### Agent 05 – Grafik a 3D specialista
**Doporučení pro budoucí panel archivu**
- Zobrazovat stav archivu jako oddělené metriky: počet vzorků, stáří poslední aktualizace, mezery podle platformy a stav integrity.
- U každé řady uvést zdroj a platformu/satelit.
- Vizuálně odlišit „data dostupná“, „data zastaralá“, „mezera v řadě“, „kadence neznámá“ a „vyžaduje registraci“.
- Neprezentovat odhad úplnosti jako přesnost měření ani jako úplnost celého historického zdroje.

### Agent 06 – Archivář a dokumentarista
**Pozitivní zjištění**
- Index obsahuje datum, počty vzorků, rozpis zdrojů a podporuje seznam souborů pro vícedílné dny.
- Validator ověřuje počty a synchronizaci indexu s `latest-status.json`.
- Backfill zapisuje atomicky přes dočasné soubory.

**Doporučení**
- Při každém backfillu archivovat plán dry-run, seznam přidaných řádků, výsledek post-auditu a identifikaci commitu.
- Ukládat historii kvality odděleně od posledního přepsaného reportu, aby bylo možné sledovat změny.
- Zachovat původní surová data a zaznamenávat provenienci každého doplněného záznamu.

## 3. Zjištěné priority

| Priorita | Zjištění | Doporučený krok |
|---|---|---|
| Vysoká | Audit a backfill slučují platformy pod jeden source ID | Zavést identitu řady a testy izolovaných mezer |
| Vysoká | Workflow archivního sběru nespouští testovací sadu | Přidat samostatný testovací job / krok |
| Střední | Poslední quality report je starý vůči času revize | Ověřit další produkční běh a stáří reportu |
| Střední | Chybí testy některých okrajových případů | Doplnit regresní testy |
| Nízká | Historie reportů kvality není verzována jako časová řada | Přidat neměnné auditní snapshoty |

## 4. Výcvikové hodnocení

Hodnocení se vztahuje na kvalitu statické odborné revize, nikoli na samostatně běžící AI agenty.

| Role | Skóre / 12 | Výsledek |
|---|---:|---|
| Vývojář X-5 | 10 | Dobrá identifikace bezpečných zápisů a hranic změn |
| Vědecký analytik | 10 | Správně upozornil na rozdílné datové produkty a limity odhadů |
| Datový specialista | 12 | Odhalil zásadní problém skupinování platforem |
| Tester | 11 | Identifikoval chybějící automatické spouštění testů a regresní případy |
| Grafik a 3D specialista | 9 | Návrh jasného rozlišení stavu dat |
| Archivář | 10 | Doporučil dohledatelnost a historii auditů |

**Souhrn:** 62 / 72 bodů. Největší přínos revize je odhalení problému v agregaci více platforem do jedné časové řady.

## 5. Rozhodnutí a další postup

Tato revize je pouze analytická. Nebyly změněny produkční skripty, archivní data, workflow ani hlavní větev.

Doporučená další etapa:
1. Připravit opravu identifikace časových řad ve vývojové větvi.
2. Přidat cílené regresní testy pro smíšené platformy.
3. Doplnit workflow o spuštění testů.
4. Spustit testy a audit na kopii/testovacích datech.
5. Předložit vlastníkovi diff, výsledky testů a rizika ke schválení.

**Vyžaduje schválení vlastníka:** jakákoli změna produkčních skriptů, spuštění backfillu v režimu `--apply`, změna archivních dat a nasazení do hlavní větve.
