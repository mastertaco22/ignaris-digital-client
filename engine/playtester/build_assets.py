"""Embeds cards.json and index.html into assets.py so the app ships as one file."""
cards = open('cards.json', encoding='utf-8').read(); page = open('index.html', encoding='utf-8').read()
import os
build = (os.environ.get('GITHUB_SHA') or 'dev')[:7]                     # the commit, so the studio can tell an old playtester from a new one
# The rules source, for Claude when it programs card effects on the user's PC (written into the effects folder as a reference)
SOURCE_FILES = ('engine.py', 'fx.py', 'textfx.py', 'bots.py', 'custom.py', 'decks.py', 'cardlib.py')   # keep in step with custom.SOURCE_FILES
src = {n: open(n, encoding='utf-8').read() for n in SOURCE_FILES}
open('assets.py', 'w', encoding='utf-8').write('CARDS_JSON = ' + repr(cards) + '\nINDEX_HTML = ' + repr(page) + '\nBUILD = ' + repr(build)
                                               + '\nSOURCES = ' + repr(src) + '\n')
