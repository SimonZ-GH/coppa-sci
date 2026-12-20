# Coppa del Mondo Sci Alpino (App mobile)

App web statica e leggera per seguire **calendario, classifiche e risultati Top 30** della Coppa del Mondo di Sci Alpino FIS, pensata per la consultazione da smartphone.

I dati vengono aggiornati automaticamente da **GitHub Actions** ogni giorno alle **08:00** e alle **17:00** (ora italiana invernale, CET).

## Come pubblicarla su GitHub (guida rapida)

1. Crea un account gratuito su [github.com](https://github.com).
2. Clicca **New** per creare un nuovo repository pubblico, ad esempio chiamato `coppa-sci`.
3. Carica tutti i file **contenuti dentro questa cartella** (`index.html`, `data.json`, `update_data.py`, `requirements.txt`, `README.md` e la cartella `.github/workflows/update.yml`) direttamente nella radice del repository.
   - *Nota:* se usi la funzione web *Upload files*, ricordati di creare anche `.github/workflows/update.yml` cliccando *Add file* → *Create new file* e scrivendo `.github/workflows/update.yml` come nome del file (GitHub non sempre lascia trascinare le cartelle nascoste che iniziano con il punto).
4. Attiva **GitHub Pages**:
   - Vai in **Settings** → **Pages**.
   - Sotto *Branch*, seleziona `main` e `/ (root)`, poi clicca **Save**.
   - Dopo 1-2 minuti la tua app sarà raggiungibile su `https://TUO-USERNAME.github.io/coppa-sci/`.
5. Attiva i permessi per l'aggiornamento automatico:
   - Vai in **Settings** → **Actions** → **General** → *Workflow permissions*.
   - Seleziona **Read and write permissions** e clicca **Save**.
6. Per fare subito una prova:
   - Vai nella scheda **Actions** → **Aggiorna dati Coppa del Mondo** → **Run workflow**.

## Aggiungerla alla schermata Home del telefono

- **iPhone (Safari):** apri l'indirizzo della app → icona **Condividi** → *Aggiungi alla schermata Home*.
- **Android (Chrome):** apri l'indirizzo della app → menu `⋮` → *Aggiungi a schermata Home*.

## Personalizzare gli orari di aggiornamento

Nel file `.github/workflows/update.yml` trovi:
```yaml
- cron: '0 7,16 * * *'
```
Gli orari sono in **UTC** (in inverno l'Italia è UTC+1, quindi `7` = 08:00 e `16` = 17:00). Per aggiungere o cambiare un controllo serale per le gare americane (che spesso terminano verso le 18:00-19:00 italiane), puoi ad esempio cambiarlo in `'0 7,16,19 * * *'` (08:00, 17:00 e 20:00 italiane).
