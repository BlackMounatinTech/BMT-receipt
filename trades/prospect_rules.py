"""New prospect screening only. Never apply to existing inbox coverage."""
import re
from urllib.parse import unquote
_ID=re.compile(r'cleaning|houseclean|maidservice|housemaid|cleaners?\b|cleaners?(?:services?|company|llc|inc)|janitor(?:ial)?|housekeep(?:er|ing)|maidservices?|(?:pressure|power|soft)wash|(?:house|window|carpet|office|commercial|residential)clean|windowwash')
_TEXT=re.compile(r'\b(?:janitorial|housekeeping|maid services?|(?:power|pressure|soft|window)[ -]?wash(?:ing|ers?)?|(?:house|home|window|commercial|residential|office|carpet|gutter|domestic|airbnb|move.out|post.construction|exterior|roof|deep) clean(?:ing|ers?)|(?:startup|professional|residential|commercial) cleaners?|cleaning (?:business|company|services?|crew|clients?|jobs?|customers?|startup|contracts?|leads?|firm)|(?:as a|i am a|i.m a|we are) (?:professional )?cleaner|(?:i|we) clean (?:houses|homes|offices|windows|carpets))\b',re.I)
def cleaning_business(r):
    if re.fullmatch(r'(?:maids?|cleaners?|housekeepers?|janitors?)',str(r.get('trade','')).strip(),re.I):return True
    for key in ('name','profile','handle','trade','business','company'):
        v=unquote(str(r.get(key) or '')).casefold().strip('/')
        if _ID.search(re.sub('[^a-z0-9]','',v)):return True
    return bool(_TEXT.search(' '.join(str(r.get(k) or '') for k in ('title','body','text','excerpt','pain','evidence','launch_evidence','tradeEvidence','description','startup','problem','owner'))))
