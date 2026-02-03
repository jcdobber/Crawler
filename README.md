# Ingekomen Stukken Watcher

Deze kleine tool controleert de pagina met *ingekomen stukken* en geeft een korte samenvatting zodra er nieuwe items verschijnen.

## Gebruik

Eenmalige check:

```bash
python ingekomen_stukken_watcher.py --once
```

Doorlopend elke 10 minuten (standaard):

```bash
python ingekomen_stukken_watcher.py
```

### Handige opties

- Gebruik een RSS-feed (als die beschikbaar is):
  ```bash
  python ingekomen_stukken_watcher.py --rss-url "https://raadvanalmere.nl/feed"
  ```
- Alleen relevante links selecteren met een regex:
  ```bash
  python ingekomen_stukken_watcher.py --link-regex "/ingekomen-stukken/"
  ```
- Samenvatting korter of langer maken:
  ```bash
  python ingekomen_stukken_watcher.py --max-sentences 3 --max-chars 500
  ```

## Werking

- De script onthoudt welke links al gezien zijn in `.ingekomen_state.json`.
- Voor elke nieuwe link wordt de detailpagina opgehaald en worden de eerste zinnen van de tekst gebruikt als samenvatting.
- Als de site een RSS-feed heeft, is dat vaak de betrouwbaarste manier om nieuwe items te detecteren.

## Tips

Als je merkt dat er te veel of te weinig links worden gevonden, pas dan `--link-regex` of `--allowed-tags` aan.
