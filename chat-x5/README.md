# CHAT X-5
Česká chatovací aplikace s veřejnými místnostmi.

## Online konfigurace
1. Vytvoř projekt v Supabase.
2. Spusť celý soubor `supabase-schema.sql` v Supabase SQL Editoru.
3. V Project Settings → API zkopíruj Project URL a veřejný anon/publishable klíč.
4. Otevři CHAT X-5, vlož oba údaje do úvodního nastavení.
5. V Authentication → URL Configuration nastav Site URL na GitHub Pages adresu aplikace.
6. V Authentication → Providers → Email nastav potvrzování e-mailů dle potřeby.

## Funkce
- Registrace a přihlášení e-mailem.
- Veřejné místnosti Obecný chat, Novinky a Technika.
- Načítání zpráv z databáze a realtime příjem.
- RLS: číst a psát mohou pouze přihlášení; uživatel může vložit pouze zprávu pod svým ID.
- PWA manifest a service worker.

## Bezpečnost a omezení
Do aplikace patří pouze veřejný anon/publishable klíč. Nikdy nevkládej service_role/secret key. Soukromé zprávy, moderace a mazání zpráv jsou další vývojová etapa. Skutečný online provoz vyžaduje vlastní Supabase URL a klíč vlastníka projektu.
