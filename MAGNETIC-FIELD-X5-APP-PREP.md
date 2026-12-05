# MAGNETIC FIELD X-5 – přípravná fáze

## Účel
Samostatný Android testovací obal pro existující observatoř X-5:
https://tmik407.github.io/Kosmick-observato-/magnetotail-substorm-watch.html

## Základní identita
- Název: MAGNETIC FIELD X-5
- Android application ID: `cz.x5.magneticfield` (před produkčním vydáním ověřit, že není již použit)
- Jazyk rozhraní: čeština
- Zamýšlená cena: 30 Kč, jednorázově (zatím pouze plán; Play Console není založena)
- Cílová platforma: Android

## Co je připraveno
Workflow `.github/workflows/build-magnetic-field-x5-apk.yml` vytvoří testovací APK přes GitHub Actions po ručním spuštění. APK se nabídne jako krátkodobý artefakt pro instalaci a ověření na vlastním zařízení.

## Důležité omezení této fáze
Toto je pouze technický testovací obal, který načítá existující webovou observatoř. Není to hotová aplikace připravená k prodeji na Google Play. Před publikováním je nutné doplnit a ověřit samostatnou mobilní užitnou hodnotu, offline chování, ikony a grafické podklady, zásady ochrany osobních údajů, formulář Data safety, podepsaný Android App Bundle (AAB), cílovou úroveň API podle aktuálních pravidel Google Play a celý proces testování.

## Ochrana stávajícího projektu
Přípravné soubory jsou na samostatné větvi `x5-magnetic-field-app-prep`. Stávající webové stránky, datové archivy a produkční workflow se nemění.

## Další kroky
1. Spustit workflow a ověřit, že se testovací APK sestaví.
2. Nainstalovat APK na Android zařízení a ověřit navigaci, grafy, aktualizaci dat a chování při výpadku připojení.
3. Na základě testu navrhnout skutečné nativní funkce a samostatný design aplikace.
4. Teprve poté připravit produkční AAB a materiály pro Google Play.
