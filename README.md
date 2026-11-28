# Telegram Bio - ListenBrainz

Bot Telegram che aggiorna automaticamente un messaggio sul canale bio con la traccia attualmente in riproduzione da **ListenBrainz**.

## Caratteristiche

- **Now Playing / Was Playing**: monitora la traccia attualmente in ascolto tramite l'API di ListenBrainz e cambia lo stato in "Was playing" quando la riproduzione si ferma.
- **Cover Art Archive & Fallback gratuiti**: estrae automaticamente l'immagine dell'album da Cover Art Archive (`coverartarchive.org`) tramite MBID o CAA ID. Se non disponibile su ListenBrainz/MusicBrainz, effettua una ricerca automatica di fallback tramite le API pubbliche gratuite di **Deezer** e **iTunes** (ad alta risoluzione).
- **Loved Tracks**: rileva se la traccia è tra i preferiti dell'utente (mostrando ❤️ invece di 🎵).
- **Link ai servizi di streaming**: genera link di ricerca per YouTube Music, Spotify, Deezer e SoundCloud.
- **Supporto Docker**: pronto per l'avvio tramite Docker e Docker Compose.

## Configurazione

Crea il file `secret/data.json` prendendo come riferimento [data.json.example](file:///home/andrea/dev/telegram-bio/data.json.example):

```json
{
    "token": "IL_TUO_TELEGRAM_BOT_TOKEN",
    "listenbrainz_username": "IL_TUO_USERNAME_LISTENBRAINZ",
    "listenbrainz_token": "OPZIONALE_USER_TOKEN_LISTENBRAINZ",
    "canale_bio": -1001730850939,
    "canale_log": -1001741378490,
    "msg_id": 7,
    "console_logs": true,
    "verbose_logs": false
}
```

### Parametri di configurazione

- `token`: il token del bot Telegram ottenuto da @BotFather.
- `listenbrainz_username`: il tuo username su ListenBrainz.
- `listenbrainz_token` *(opzionale)*: il tuo User Token per autenticare le richieste a ListenBrainz.
- `canale_bio`: l'ID del canale Telegram dove si trova il messaggio bio.
- `msg_id`: l'ID del messaggio da modificare nel canale bio.
- `console_logs` *(default: true)*: se `true`, stampa log chiari e leggibili sulla console ad ogni evento rilevante (avvio, cambio brano, modifiche Telegram, errori). Se `false`, disattiva i log ordinari mantenendo solo gli errori critici.
- `verbose_logs` *(default: false)*: se `true`, mostra log dettagliati anche per ogni singolo polling periodico di controllo (ogni 10s).
*(I log possono essere controllati anche tramite le variabili d'ambiente `CONSOLE_LOGS=true/false` e `VERBOSE_LOGS=true/false`).*

> **Nota:** Per retrocompatibilità, se presente `last_fm_username` nel file di configurazione verrà utilizzato come fallback per ListenBrainz.

## Avvio

### Con Docker Compose (consigliato)

```bash
docker compose up -d --build
```

### In locale

1. Installa i requisiti:
   ```bash
   pip install -r requirements.txt
   ```
2. Avvia il bot:
   ```bash
   python bot.py
   ```

## Test

Per eseguire i test unitari:

```bash
python3 -m unittest discover -s tests -v
```
