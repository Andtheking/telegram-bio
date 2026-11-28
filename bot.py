from telegram.ext import Application
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram import Message

import html
import asyncio
import os
import time
from datetime import datetime
from urllib.parse import quote_plus
import traceback

from utils.jsonUtils import load_configs
from utils.listenbrainz import ListenBrainzClient, Track
from jobs.logs import logEnqueue

configs = load_configs()

CANALE_LOG = configs.get('canale_log', -1001741378490)
CANALE_BIO = configs.get('canale_bio', -1001730850939)
MSG = configs.get('msg_id', 7)

TELEGRAM_TOKEN = configs.get('token', '')
LISTENBRAINZ_USERNAME = (
    configs.get('listenbrainz_username')
    or configs.get('LISTENBRAINZ_USERNAME')
    or configs.get('last_fm_username')
    or ''
)
LISTENBRAINZ_TOKEN = configs.get('listenbrainz_token') or configs.get('LISTENBRAINZ_TOKEN')
LISTENBRAINZ_API_URL = configs.get('listenbrainz_api_url', 'https://api.listenbrainz.org/1')

# Console logging settings
CONSOLE_LOGS = os.getenv(
    "CONSOLE_LOGS",
    str(configs.get("console_logs", True))
).lower() in ("true", "1", "yes")

VERBOSE_LOGS = os.getenv(
    "VERBOSE_LOGS",
    str(configs.get("verbose_logs", False))
).lower() in ("true", "1", "yes")


def log(message: str, level: str = "INFO"):
    """Log formatted message to console if console_logs is enabled."""
    if not CONSOLE_LOGS and level not in ("ERROR", "WARNING"):
        return
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now_str}] [{level}] {message}", flush=True)


def log_debug(message: str):
    """Log debug message if verbose_logs is enabled."""
    if CONSOLE_LOGS and VERBOSE_LOGS:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{now_str}] [DEBUG] {message}", flush=True)


application = Application.builder().token(TELEGRAM_TOKEN).build() if TELEGRAM_TOKEN else None

#region ListenBrainz configuration
lb_client = ListenBrainzClient(
    username=LISTENBRAINZ_USERNAME,
    auth_token=LISTENBRAINZ_TOKEN,
    api_url=LISTENBRAINZ_API_URL
)
#endregion

#region ListenBrainz on channel
class Timer:
    def __init__(self, timeout: int, callback, loop: asyncio.BaseEventLoop = None):
        self.timeout = timeout
        self._callback = callback
        self.loop = loop
        if loop is None:
            self._task = asyncio.create_task(self._job())
        else:
            self._task = loop.create_task(self._job())

    async def _job(self):
        await asyncio.sleep(self.timeout)
        await self._callback(self)

    def cancel(self):
        self._task.cancel()

richieste_a_listenbrainz = 0
now = time.time()

async def timer_callback(caller: Timer):
    global richieste_a_listenbrainz
    global now
    
    log_debug(f"Effettuate {richieste_a_listenbrainz} richieste a ListenBrainz negli ultimi {int(time.time() - now)}s")
    richieste_a_listenbrainz = 0
    
    now = time.time()
    Timer(60, timer_callback, caller.loop)

MESSAGE_TEMPLATE = '''
{status_header} 
{album_cover_tag}{track_icon} <b>{titolo}</b> {times}
🎤 <i>{artista}</i>{album_line}

{links}'''

MUSIC_LINKS_PREMIUM = '''<tg-emoji emoji-id="5929311796484642264">🔴</tg-emoji> <a href="{ytmusic_link}"> YT Music </a>
<tg-emoji emoji-id="5927186874299847675">🟢</tg-emoji> <a href="{spoti_link}"> Spotify </a>
<tg-emoji emoji-id="5929414544987264351">🟣</tg-emoji> <a href="{deezer_link}"> Deezer </a>
<tg-emoji emoji-id="5933567194246943241">🟠</tg-emoji> <a href="{soundcloud_link}"> Soundcloud </a>
'''

MUSIC_LINKS = '''🔴 [YT Music]({ytmusic_link})\n🟢 [Spotify]({spoti_link})\n🟣 [Deezer]({deezer_link})\n🟠 [Soundcloud]({soundcloud_link})'''


async def update_channel_message(track: Track, is_now_playing: bool = True):
    global richieste_a_listenbrainz
    is_loved = False
    listen_count = None
    try:
        is_loved = await lb_client.get_user_loved(track)
        richieste_a_listenbrainz += 1
    except Exception as ex:
        log_debug(f"Errore controllo loved track: {ex}")
        await logEnqueue(traceback.format_exc(chain=False, limit=1), log_type='ERROR')

    title = str(track.title)
    artist = str(track.artist)
    query = quote_plus(f"{title} {artist}")
    
    status_header = "<b>Now playing:</b>" if is_now_playing else "<b>Was playing:</b>"
    
    display_data = {
        "status_header": status_header,
        "track_icon": "❤️" if is_loved else "🎵",
        "titolo": html.escape(title),
        "artista": html.escape(artist),
        "album_cover_tag": f'<a href="{html.escape(track.cover_art)}">\u200B</a>\n' if track.cover_art else '',
        "album_line": f'\n💿 {html.escape(str(track.album))}' if track.album else '',
        "times": f"(x{listen_count})" if listen_count else '', 
        "links": MUSIC_LINKS_PREMIUM.format(
            spoti_link=f"https://open.spotify.com/search/{query}",
            ytmusic_link=f"https://music.youtube.com/search?q={query}",
            deezer_link=f"https://www.deezer.com/search/{query}",
            soundcloud_link=f"https://soundcloud.com/search?q={query}"
        )
    }
    
    formatted_text = MESSAGE_TEMPLATE.format(**display_data)
    edited_message = await try_editing(text=formatted_text)
    
    if track.cover_art:
        log_debug(f"Cover URL: {track.cover_art}")
    if is_loved:
        log_debug(f"Traccia '{title}' è tra i preferiti ❤️")
        
    text_sent = formatted_text
    if edited_message and hasattr(edited_message, 'text_html') and edited_message.text_html:
        text_sent = edited_message.text_html
        
    return edited_message, text_sent


async def listenbrainz_loop():
    Timer(60, timer_callback) # API request counter
    global richieste_a_listenbrainz
    
    last_track: Track | None = None
    last_text: str | None = None
    playing = False
    
    log(f"Avvio monitoraggio per utente: '{LISTENBRAINZ_USERNAME}'")
    log(f"Canale Telegram target: {CANALE_BIO} (messaggio ID: {MSG})")
    
    if not TELEGRAM_TOKEN or TELEGRAM_TOKEN.startswith("IL_TUO_"):
        log("Attenzione: 'token' non valido o non configurato in secret/data.json!", "WARNING")
    if not LISTENBRAINZ_USERNAME or LISTENBRAINZ_USERNAME.startswith("IL_TUO_"):
        log("Attenzione: 'listenbrainz_username' non configurato in secret/data.json!", "WARNING")

    try:
        while True:
            # API request
            try:
                log_debug(f"Interrogo ListenBrainz per '{LISTENBRAINZ_USERNAME}'...")
                track = await lb_client.get_now_playing()
                richieste_a_listenbrainz += 1
            except Exception as e:
                log(f"Errore richiesta ListenBrainz: {e}", "ERROR")
                await logEnqueue(traceback.format_exc(chain=False, limit=1), log_type='ERROR')
                await asyncio.sleep(10) # failed API request timeout
                continue
            
            if track:
                if not playing or track != last_track:
                    log(f"Brano in riproduzione: {track.artist} - {track.title}" + (f" (Album: {track.album})" if track.album else ""))
                playing = True
            else:
                if playing and last_track:
                    # Riproduzione terminata, cambia stato in 'Was playing'
                    log(f"Riproduzione terminata. Aggiorno messaggio a 'Was playing'...")
                    if last_text:
                        was_text = last_text.replace("Now playing:", "Was playing:")
                        await try_editing(text=was_text)
                    last_track = None
                    playing = False
                elif last_track is None and last_text is None:
                    # Al primo avvio: nessun brano in corso, recupera l'ultimo brano ascoltato
                    log_debug("Nessun brano in riproduzione attiva. Controllo ultimo ascolto...")
                    try:
                        last_listen = await lb_client.get_last_listen()
                        richieste_a_listenbrainz += 1
                    except Exception as e:
                        log_debug(f"Impossibile recuperare ultimo ascolto: {e}")
                        last_listen = None
                    
                    if last_listen:
                        log(f"Nessun brano in riproduzione attiva. Ultimo ascoltato: {last_listen.artist} - {last_listen.title}")
                        _, text_sent = await update_channel_message(last_listen, is_now_playing=False)
                        last_track = last_listen
                        last_text = text_sent
                    else:
                        log("Nessun brano in riproduzione attiva e nessun ascolto precedente trovato.")
                        last_text = "initialized"
                else:
                    log_debug("Nessun brano in riproduzione al momento...")
                
                await asyncio.sleep(10)
                continue

            # Se la track è la stessa di prima evita di fare tutte le richieste
            if track == last_track:
                log_debug(f"Traccia invariata ({track.title}). Salto aggiornamento.")
                await asyncio.sleep(10)
                continue

            # Aggiornamento messaggio sul canale Telegram
            _, text_sent = await update_channel_message(track, is_now_playing=True)
            last_track = track
            last_text = text_sent
            
            await asyncio.sleep(10)
    finally:
        await lb_client.close()

# Backward compatibility alias
last_fm = listenbrainz_loop

#endregion

async def try_editing(text):
    if application is None:
        log("Impossibile modificare il messaggio: token bot Telegram non valido o non configurato.", "WARNING")
        return None
    try:
        msg = await application.bot.edit_message_text(
            chat_id=CANALE_BIO, 
            message_id=MSG, 
            text=text,
            parse_mode=ParseMode.HTML
        )
        log(f"Messaggio Telegram #{MSG} nel canale {CANALE_BIO} aggiornato con successo!")
        return msg
    except BadRequest as ex:
        if "Message is not modified" in str(ex):
            log_debug("Messaggio Telegram non modificato (il contenuto è identico).")
        else:
            log(f"Errore Telegram BadRequest: {ex}", "ERROR")
            print(traceback.format_exc(chain=False, limit=1))
    except Exception as ex:
        log(f"Errore durante la modifica del messaggio: {ex}", "ERROR")
        await logEnqueue(traceback.format_exc(chain=False, limit=1), log_type='ERROR')
    return None

if __name__ == "__main__":
    log("Avvio del bot Telegram Bio...")
    asyncio.run(listenbrainz_loop())
