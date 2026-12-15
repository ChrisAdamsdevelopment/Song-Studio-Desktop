"""Local English pronunciation aids. Dictionary estimates, not sung meter or AI."""
from collections import defaultdict
from functools import lru_cache
import re
from pathlib import Path
HERE = Path(__file__).resolve().parent

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
TAG = re.compile(r"\[[^\]\r\n]*\]|\([^()\r\n]*\)")
MAX_LINE = 1000

def normalized(word):
    return word.lower().replace("’", "'")

def syllables(phones):
    return sum(p[-1:].isdigit() for p in phones)

def rhyme_key(phones):
    # Last stressed vowel through the end; unstressed-only variants have no key.
    for i in range(len(phones)-1,-1,-1):
        if phones[i][-1:] in ("1","2"):
            return tuple(re.sub(r"\d$", "", p) for p in phones[i:])
    return None

@lru_cache(maxsize=1)
def lexicon():
    entries=defaultdict(list)
    for line in (HERE/"cmudict.dict").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith(";;;"):continue
        word,*phones=line.split(" #",1)[0].split()
        entries[re.sub(r"\(\d+\)$","",word)].append(phones)
    ranks={w:i for i,w in enumerate((HERE/"lyric_word_rank.txt").read_text(encoding="utf-8").splitlines())}
    index=defaultdict(set)
    for word, variants in entries.items():
        if not re.fullmatch(r"[a-z]+(?:'[a-z]+)?",word):
            continue
        for phones in variants:
            key=rhyme_key(phones)
            if key:index[key].add(word)
    return entries,index,ranks

def analyze_line(line):
    if not isinstance(line,str) or len(line)>MAX_LINE or "\n" in line or "\r" in line:
        raise ValueError("Select one lyric line, up to 1000 characters.")
    entries,index,ranks=lexicon()
    masked=TAG.sub(lambda m:" "*len(m.group()),line)
    if any(c in masked for c in "[]()"):raise ValueError("Complete the performance cue before checking this line.")
    spans=list(WORD.finditer(masked))
    words=[m.group() for m in spans]
    counts=[];unknown=[]
    for word in words:
        variants=entries.get(normalized(word),[])
        ns=sorted({syllables(p) for p in variants if syllables(p)})
        counts.append({"word":word,"counts":ns})
        if not ns:unknown.append(word)
    low=sum(min(w["counts"]) for w in counts if w["counts"])
    high=sum(max(w["counts"]) for w in counts if w["counts"])
    end=normalized(words[-1]) if words else ""
    variants=entries.get(end,[])
    keys={k for p in variants if (k:=rhyme_key(p))}
    matches=set().union(*(index[k] for k in keys)) if keys else set()
    matches.discard(end)
    matches={w for w in matches if w in ranks}
    # Rank by matching syllable count then ordinary length; no semantic claims.
    target_counts={syllables(p) for p in variants}
    def rank(w):
        same=any(syllables(p) in target_counts for p in entries[w] if rhyme_key(p) in keys)
        return (not same,ranks[w],w)
    rhymes=[]
    for w in sorted(matches,key=rank)[:24]:
        ns=sorted({syllables(p) for p in entries[w] if rhyme_key(p) in keys})
        rhymes.append({"word":w,"counts":ns})
    return {"words":counts,"known_syllables_min":low,"known_syllables_max":high,
            "complete":not unknown,"unknown":unknown,"end_word":words[-1] if words else "",
            "rhymes":rhymes,"method":"English pronunciation dictionary; alternatives may vary by accent.",
            "end_span_utf16":[len(line[:spans[-1].start()].encode("utf-16-le"))//2,len(line[:spans[-1].end()].encode("utf-16-le"))//2] if spans else None}
