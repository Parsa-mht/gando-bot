import json
import os
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

HOME = 'https://gandocinema.ir/'
STATE = Path('seen.json')


def fetch(url, payload=None):
    headers = {'User-Agent': 'GandoShowtimeNotifier/1.0'}
    if payload is not None:
        headers['Content-Type'] = 'application/json'
    data = None if payload is None else json.dumps(payload).encode()
    with urlopen(Request(url, data=data, headers=headers), timeout=25) as response:
        return response.read()


def showtimes(html):
    soup = BeautifulSoup(html, 'html.parser')
    cards = soup.select('.ctp-movies-grid a.ctp-movie-card')
    if not cards:
        raise ValueError('No cards found; page may be empty or its layout may have changed.')
    found = {}
    for card in cards:
        if not card.select_one('.ctp-card-status-onair'):
            continue
        name = card.select_one('.ctp-movie-card-title')
        times = [x.get_text(' ', strip=True) for x in card.select('.ctp-card-showtime')]
        link = urlsplit(urljoin(HOME, card.get('href', '')))
        if (not name or not name.get_text(strip=True) or len(times) != 2 or not all(times)
                or link.scheme != 'https' or link.netloc != 'gandocinema.ir'
                or not link.path.startswith('/movies/')):
            raise ValueError('An active card could not be parsed.')
        url = link._replace(query='', fragment='').geturl()
        key = json.dumps([url, *times], ensure_ascii=False)
        found[key] = f'🎬 سانس جدید گاندو\n{name.get_text(" ", strip=True)}\n{times[0]} | {times[1]}\n{url}'
    return found


def telegram(method, payload):
    try:
        token = os.environ['TELEGRAM_BOT_TOKEN'].strip()
        result = json.loads(fetch(f'https://api.telegram.org/bot{token}/{method}', payload))
        if not result.get('ok'):
            raise ValueError('API returned ok=false')
        return result['result']
    except Exception as error:
        # Do not print the URL, since it contains the bot token.
        status = getattr(error, 'code', None)
        raise RuntimeError(f'Telegram {method} failed ({status or type(error).__name__}).') from None


def send(text):
    telegram('sendMessage', {'chat_id': os.environ['TELEGRAM_CHAT_ID'].strip(), 'text': text})


def save(seen):
    temp = STATE.with_suffix('.tmp')
    temp.write_text(json.dumps(sorted(seen), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(STATE)


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else ''
    if arg == '--chat-id':
        chats = {}
        for update in telegram('getUpdates', {'allowed_updates': ['message']}):
            message = update.get('message', {})
            chat = message.get('chat', {})
            if chat.get('type') == 'private':
                chats[chat['id']] = chat.get('username') or chat.get('first_name', '')
        for cid, name in chats.items():
            print(cid, name)
        if not chats:
            raise RuntimeError('No private messages found. Send /start to your bot and retry.')
        return
    if arg == '--test-message':
        send('✅ اعلان آزمایشی ربات گاندو')
        return
    current = showtimes(fetch(HOME))
    if arg == '--preview':
        print('\n\n'.join(current.values()))
        return
    if not STATE.exists():
        if not current:
            raise RuntimeError('No active showtimes; baseline was not created.')
        save(set(current))
        print(f'Baseline: {len(current)} showtimes; no notifications sent.')
        return
    seen = set(json.loads(STATE.read_text(encoding='utf-8')))
    count = 0
    for key, text in current.items():
        if key not in seen:
            send(text)
            seen.add(key)
            save(seen)
            count += 1
    print(f'Current: {len(current)}; notifications sent: {count}.')


if __name__ == '__main__':
    main()
