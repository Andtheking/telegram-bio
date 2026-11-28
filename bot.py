from telegram.ext import Application
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram import Message

import html
import asyncio
import time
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
    
    print(f"Effettuate {richieste_a_listenbrainz} richieste a ListenBrainz in {time.time() - now}")
    richieste_a_listenbrainz = 0
    
    now = time.time()
    Timer(60, timer_callback, caller.loop)

MESSAGE_TEMPLATE = '''
<b>Now playing:</b> 
{album_cover_tag}{track_icon} <b>{titolo}</b> {times}
🎤 <i>{artista}</i>{album_line}

{links}'''

MUSIC_LINKS_PREMIUM = '''<tg-emoji emoji-id="5929311796484642264">🔴</tg-emoji> <a href="{ytmusic_link}"> YT Music </a>
<tg-emoji emoji-id="5927186874299847675">🟢</tg-emoji> <a href="{spoti_link}"> Spotify </a>
<tg-emoji emoji-id="5929414544987264351">🟣</tg-emoji> <a href="{deezer_link}"> Deezer </a>
<tg-emoji emoji-id="5933567194246943241">🟠</tg-emoji> <a href="{soundcloud_link}"> Soundcloud </a>
'''

MUSIC_LINKS = '''🔴 [YT Music]({ytmusic_link})\n🟢 [Spotify]({spoti_link})\n🟣 [Deezer]({deezer_link})\n🟠 [Soundcloud]({soundcloud_link})'''

async def listenbrainz_loop():
    Timer(60, timer_callback) # API request counter
    global richieste_a_listenbrainz
    
    last_track: Track | None = None
    last_text: str | None = None
    playing = True
    
    try:
        while True:
            await asyncio.sleep(10)
            
            # API request
            try:
                track = await lb_client.get_now_playing()
                richieste_a_listenbrainz += 1
            except Exception as e:
                await logEnqueue(traceback.format_exc(chain=False, limit=1), log_type='ERROR')
                await asyncio.sleep(10) # failed API request timeout
                continue
            
            if track:
                playing = True
            elif last_track:
                # If no track is being listened now, change text to "was"
                if last_text:
                    await try_editing(text=last_text.replace("Now playing", "Was playing"))
                last_track = None # reset so next iterations are skipped
                playing = False
            
            # Skip
            if not playing or not track:
                continue

            # Se la track è la stessa di prima evita di fare tutte le richieste a ListenBrainz
            if track == last_track:
                continue
            
            is_loved = False
            listen_count = None
            try:
                is_loved = await lb_client.get_user_loved(track)
                richieste_a_listenbrainz += 1
            except Exception as ex:
                await logEnqueue(traceback.format_exc(chain=False, limit=1), log_type='ERROR')

            title = str(track.title)
            artist = str(track.artist)
            query = quote_plus(f"{title} {artist}")
            
            display_data = {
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
            
            last_track = track
            if edited_message and hasattr(edited_message, 'text_html') and edited_message.text_html:
                last_text = edited_message.text_html
            else:
                last_text = formatted_text
    finally:
        await lb_client.close()

# Backward compatibility alias
last_fm = listenbrainz_loop

#endregion

async def try_editing(text):
    if application is None:
        return None
    try:
        return await application.bot.edit_message_text(
            chat_id=CANALE_BIO, 
            message_id=MSG, 
            text=text,
            parse_mode=ParseMode.HTML
        )
    except BadRequest as ex:
        if "Message is not modified" in str(ex):
            print("Messaggio non modificato. Forse hai appena avviato il bot?")
        else:
            print(traceback.format_exc(chain=False, limit=1))
    except Exception as ex:
        await logEnqueue(traceback.format_exc(chain=False, limit=1), log_type='ERROR')

if __name__ == "__main__":
    asyncio.run(listenbrainz_loop())
