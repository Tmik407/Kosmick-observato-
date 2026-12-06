# CHAT X-5 — bezpečné zálohování historie

Tento postup je určen pro vlastníka projektu. Nic nemaže ani nemění v tabulce `public.messages`.

## Ruční export historie před změnou

1. Otevři Supabase Dashboard projektu CHAT X-5 → SQL Editor.
2. Spusť pouze tento dotaz:

```sql
select id, room, user_id, nickname, content, created_at
from public.messages
order by id asc;
```

3. Ve výsledcích SQL Editoru použij export výsledků do CSV (pokud je dostupný), případně zkopíruj výsledky do zabezpečeného souboru CSV.
4. Ulož kopii mimo projekt Supabase, například do zabezpečeného úložiště. Export obsahuje uživatelská jména a obsah zpráv — nesdílej jej veřejně.

## Před každou změnou databáze

- Nejprve vytvoř nový export historie.
- Zkontroluj, že export obsahuje očekávaný počet řádků a poslední zprávy.
- Nepoužívej `DROP TABLE`, `TRUNCATE` ani mazací migrace na `public.messages`.
- Změny schématu nejdříve testuj odděleně a vždy zachovej možnost návratu.

## Obnova

Obnovu neprováděj naslepo přes hromadný INSERT. Nejprve ověř strukturu CSV, existující ID a duplicity. Obnova musí být provedena kontrolovaným postupem, aby nevznikly duplicitní zprávy ani nebyly přepsány novější záznamy.

## Důležité omezení

Tento návod připravuje bezpečný ruční export; sám o sobě nevytváří automatickou ani nezávislou zálohu. Pro skutečné automatické zálohy použij zálohování databáze dostupné v tarifu Supabase nebo samostatný zabezpečený export mimo tento projekt.
