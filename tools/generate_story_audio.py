"""Regenerate The Story narration on macOS using its installed Daniel voice.

No API keys or external speech service required. Run from any directory:
    python3 tools/generate_story_audio.py
"""
from pathlib import Path
from html.parser import HTMLParser
import hashlib
import json
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VOICE = 'Daniel'
RATE = 160


class StoryParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.capture = False
        self.current = ''
        self.context = ''
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'p' and attrs.get('class') == 'vision-story-context':
            self.capture = 'context'
            self.current = ''
        if tag == 'div' and attrs.get('class') == 'vision-story-prose':
            self.inside = True
        if tag == 'p' and self.inside:
            self.capture = 'story'
            self.current = ''

    def handle_data(self, data):
        if self.capture:
            self.current += data

    def handle_endtag(self, tag):
        if tag == 'p' and self.capture:
            if self.capture == 'context':
                self.context = self.current
            else:
                self.paragraphs.append(self.current)
            self.capture = False
        if tag == 'div' and self.inside:
            self.inside = False


def integer_words(number):
    small = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven',
             'eight', 'nine', 'ten', 'eleven', 'twelve', 'thirteen', 'fourteen',
             'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen']
    tens = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety']
    if number < 20:
        return small[number]
    if number < 100:
        return tens[number // 10] + (' ' + small[number % 10] if number % 10 else '')
    for scale, name in [(1000000000, 'billion'), (1000000, 'million'), (1000, 'thousand'), (100, 'hundred')]:
        if number >= scale:
            return integer_words(number // scale) + ' ' + name + (' ' + integer_words(number % scale) if number % scale else '')


def spoken_money(match):
    amount = match.group(2).replace(',', '')
    whole, _, fraction = amount.partition('.')
    result = integer_words(int(whole))
    if fraction and int(fraction):
        result += ' point ' + ' '.join(integer_words(int(digit)) for digit in fraction)
    if match.group(3):
        result += ' ' + match.group(3).strip()
    return result + (' U.S. dollars' if match.group(1) else ' dollars')


def prepare_speech(text):
    text = re.sub(r'(US)?\$([\d,]+(?:\.\d+)?)(\s+(?:million|billion))?', spoken_money, text)
    for original, spoken in [
        ('December 1, 2026', 'December first, twenty twenty-six'),
        ('January 31', 'January thirty-first'), ('April 5', 'April fifth'),
        ('2026', 'twenty twenty-six'), ('2027', 'twenty twenty-seven'), ('2028', 'twenty twenty-eight'),
        ('10×', 'ten times'), ('C63 S', 'C sixty-three S'), ('CRM', 'C R M'),
        ('EBITDA', 'E B I T D A'), ('M&A', 'M and A'), ('QA', 'Q A'), ('USD', 'U.S. dollars')
    ]:
        text = text.replace(original, spoken)
    return text


def main():
    if not shutil.which('say') or not shutil.which('afconvert'):
        raise SystemExit('Regeneration needs macOS say and afconvert. The committed M4A works on other platforms.')
    parser = StoryParser()
    parser.feed((ROOT / 'crm_templates/vision_story.html').read_text())
    if not parser.context or len(parser.paragraphs) < 20:
        raise SystemExit('The story context or full narrative could not be extracted.')
    source = '\n\n'.join(['The Story.', parser.context, *parser.paragraphs])
    speech = prepare_speech(source)
    destination = ROOT / 'crm_static/audio/the-story.m4a'
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='bmt-story-audio-') as folder:
        folder = Path(folder)
        transcript = folder / 'spoken.txt'
        transcript.write_text(speech)
        raw = folder / 'the-story.aiff'
        print('Narrating', len(parser.paragraphs), 'paragraphs with', VOICE, flush=True)
        subprocess.run(['say', '-v', VOICE, '-r', str(RATE), '-f', str(transcript), '-o', str(raw)], check=True)
        info = subprocess.check_output(['afinfo', str(raw)], text=True)
        duration = float(re.search(r'estimated duration:\s*([\d.]+)', info).group(1))
        if duration < 300:
            raise SystemExit('Narration is unexpectedly short; refusing to replace the audio.')
        encoded = folder / 'the-story.m4a'
        subprocess.run(['afconvert', '-f', 'm4af', '-d', 'aac', '-b', '64000', '-q', '127', '--soundcheck-generate', '--media-kind', 'Audiobook', str(raw), str(encoded)], check=True)
        shutil.copyfile(encoded, destination)
    manifest = dict(voice=VOICE, words_per_minute=RATE, story_paragraphs=len(parser.paragraphs),
                    duration_seconds=duration, source_sha256=hashlib.sha256(source.encode()).hexdigest(),
                    speech_sha256=hashlib.sha256(speech.encode()).hexdigest(),
                    audio_sha256=hashlib.sha256(destination.read_bytes()).hexdigest())
    (ROOT / 'tools/story_audio_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(dict(file=str(destination), duration_seconds=duration, bytes=destination.stat().st_size)), flush=True)


if __name__ == '__main__':
    main()
