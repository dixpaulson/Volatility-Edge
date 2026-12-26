"""Public sentiment: headline tone, analysts, short interest and Reddit attention.

Headline tone is a transparent word-and-pattern score, not a language model, so
it runs anywhere for free. A headline only counts for a stock if it names it:
Yahoo tags many general lists with a dozen tickers.
"""
from __future__ import annotations

import re
import time

# ---------------------------------------------------------------- who is the headline about?
LEGAL = (r"(,?\s+(incorporated|inc\.?|corporation|corp\.?|companies|company|co\.?|& co\.?|plc|ltd\.?|limited|"
         r"n\.?v\.?|s\.?a\.?|l\.?p\.?|pbc|holdings?|group|trust|international|class [a-c]))+$")
# How headlines actually name these companies. Everything else uses the legal name without its suffixes.
ALIAS = {
    "GOOGL": ["Alphabet", "Google"], "META": ["Meta", "Facebook"], "SPCX": ["SpaceX"], "BRK-A": ["Berkshire"],
    "AMZN": ["Amazon"], "AVGO": ["Broadcom"], "LLY": ["Eli Lilly", "Lilly"], "MU": ["Micron"],
    "JPM": ["JPMorgan", "JP Morgan", "J.P. Morgan"], "AMD": ["AMD", "Advanced Micro"], "XOM": ["Exxon", "ExxonMobil"],
    "JNJ": ["Johnson & Johnson", "J&J"], "CSCO": ["Cisco"], "PLTR": ["Palantir"], "COST": ["Costco"],
    "PANW": ["Palo Alto Networks", "Palo Alto"], "PG": ["Procter & Gamble", "Procter", "P&G"],
    "KO": ["Coca-Cola", "Coca Cola", "Coke"], "GE": ["GE Aerospace"], "MRK": ["Merck"], "HD": ["Home Depot"],
    "BAC": ["Bank of America", "BofA"], "UNH": ["UnitedHealth", "UnitedHealthcare"], "ANET": ["Arista"],
    "PM": ["Philip Morris"], "RTX": ["RTX", "Raytheon"], "CAT": ["Caterpillar"], "TMO": ["Thermo Fisher"],
    "CRWD": ["CrowdStrike"], "IBM": ["IBM"], "GS": ["Goldman"], "DIS": ["Disney"], "LRCX": ["Lam Research"],
    "DELL": ["Dell"], "GEV": ["GE Vernova"], "BABA": ["Alibaba"], "VZ": ["Verizon"], "AXP": ["American Express", "Amex"],
    "GILD": ["Gilead"], "ARM": ["Arm Holdings", "Arm"], "ABT": ["Abbott"], "C": ["Citigroup", "Citi"], "KLAC": ["KLA"],
    "TMUS": ["T-Mobile"], "QCOM": ["Qualcomm"], "NEE": ["NextEra"], "DE": ["Deere"], "SCHW": ["Schwab"],
    "TJX": ["TJX"], "ISRG": ["Intuitive Surgical"], "MRVL": ["Marvell"], "LMT": ["Lockheed"],
    "STX": ["Seagate"], "CB": ["Chubb"], "SPGI": ["S&P Global"], "VRTX": ["Vertex"], "PGR": ["Progressive Corp", "Progressive"],
    "ETN": ["Eaton"], "PDD": ["PDD", "Pinduoduo", "Temu"], "MO": ["Altria"], "BA": ["Boeing"], "SPOT": ["Spotify"],
    "UBER": ["Uber"], "ADP": ["Automatic Data Processing"], "LOW": ["Lowe's", "Lowe’s", "Lowes"],
    "PH": ["Parker-Hannifin", "Parker Hannifin", "ParkerHannifin"], "BMY": ["Bristol-Myers", "Bristol Myers"],
    "CME": ["CME Group", "CME"], "BKNG": ["Booking Holdings", "Booking.com"], "SO": ["Southern Company"],
    "REGN": ["Regeneron"], "HCA": ["HCA"], "COF": ["Capital One"], "MAR": ["Marriott"], "VLO": ["Valero"],
    "CVS": ["CVS"], "MRSH": ["Marsh McLennan", "Marsh & McLennan", "Marsh"], "PWR": ["Quanta Services"],
    "SNDK": ["SanDisk"], "MPC": ["Marathon Petroleum"], "CEG": ["Constellation Energy"], "HWM": ["Howmet"],
    "UPS": ["UPS", "United Parcel"], "MMM": ["3M"], "BNY": ["BNY", "Bank of New York"], "WM": ["Waste Management", "WM"],
    "MSI": ["Motorola Solutions"], "WMB": ["Williams Companies", "Williams Cos"], "EMR": ["Emerson"],
    "TT": ["Trane"], "MNST": ["Monster Beverage"], "JCI": ["Johnson Controls"], "MCO": ["Moody's", "Moody’s"],
    "KKR": ["KKR"], "ELV": ["Elevance"], "RCL": ["Royal Caribbean"], "USB": ["U.S. Bancorp", "US Bancorp", "U.S. Bank"],
    "NOC": ["Northrop"], "EPD": ["Enterprise Products"], "MDLZ": ["Mondelez"], "PNC": ["PNC"],
    "ITW": ["Illinois Tool Works"], "TRV": ["Travelers"], "HLT": ["Hilton"], "CDNS": ["Cadence"],
    "GM": ["GM", "General Motors"], "CL": ["Colgate"], "NSC": ["Norfolk Southern"], "FCX": ["Freeport"],
    "HON": ["Honeywell"], "AJG": ["Gallagher"], "VRT": ["Vertiv"], "SPG": ["Simon Property"],
    "ORLY": ["O'Reilly", "O’Reilly"], "MPWR": ["Monolithic Power"], "TDG": ["TransDigm"], "CI": ["Cigna"],
    "SLB": ["SLB", "Schlumberger"], "AEP": ["American Electric Power"], "APO": ["Apollo Global", "Apollo"],
    "HOOD": ["Robinhood"], "NXPI": ["NXP"], "GWW": ["Grainger"], "TRGP": ["Targa Resources", "Targa Stock"], "DLR": ["Digital Realty"],
    "HPE": ["Hewlett Packard Enterprise", "HPE"], "APD": ["Air Products"], "NU": ["Nu Holdings", "Nubank"],
    "NDAQ": ["Nasdaq Inc"], "LNG": ["Cheniere"], "ROST": ["Ross Stores"], "EW": ["Edwards Lifesciences"],
    "OKE": ["ONEOK", "Oneok"], "D": ["Dominion Energy"], "LITE": ["Lumentum"], "BDX": ["Becton"], "IDXX": ["IDEXX"],
    "O": ["Realty Income"], "PCAR": ["Paccar"], "DAL": ["Delta Air", "Delta Airlines"], "HONA": ["Honeywell Aerospace"],
    "KEYS": ["Keysight"], "VMRK": ["Vivmark", "AvalonBay"], "OXY": ["Occidental"], "A": ["Agilent"],
    "LHX": ["L3Harris"], "XEL": ["Xcel"], "TFC": ["Truist"], "CCEP": ["Europacific"], "F": ["Ford"], "VST": ["Vistra"],
    "AON": ["Aon"], "ANT": ["Anthropic"], "NET": ["Cloudflare"], "CRM": ["Salesforce"], "NOW": ["ServiceNow"],
    "BAM": ["Brookfield Asset Management", "Brookfield"], "UI": ["Ubiquiti"], "MELI": ["MercadoLibre", "Mercado Libre"],
}
# These names are ordinary words too, so capitalisation matters.
ORDINARY = {"Progressive", "Travelers", "Coherent", "Cadence", "Apollo", "Vertex", "Visa", "Arm", "Meta", "Ford", "Chubb",
            "Marsh", "Linde", "Corning", "Emerson", "Paccar", "Eaton", "Trane", "Coke", "Block"}
SPECIAL = {"NDAQ": (r"\bNDAQ\b|\bNasdaq,? Inc\b|\bNasdaq Stock\b(?! Market| Exchange)|"
                    r"\bNasdaq (?:beats|misses|raises|cuts|posts|reports|to acquire|buys)\b"),
           "TGT": (r"^Target\b(?! price)|\bTarget(?:[’']s)? (?:Stock|Shares|Corp|Earnings|CEO|Stores?|Sales|Q[1-4]|Circle)\b|"
                   r"(?:Walmart|Costco|Alibaba|Amazon|Kohl[’']s|Macy[’']s)\b.{0,30}\b(?<!Price )Target\b|\bvs\.? Target\b|\(TGT\)")}
# Tickers that are also everyday words or other acronyms only count in brackets, like (ALL).
WORDY = set("""ALL NOW LOW ICE CAT COP KEYS HUM MET WELL FAST COST SNOW DASH SHOP APP ARM ANT NET SPOT HOOD COR TEL
CRM MAR PSA LIN LNG USB ADP AME CTAS META LITE COHR BNY CAH""".split())
BROKERS = {"JPM", "BAC", "MS", "GS", "WFC", "C", "TFC", "KKR", "USB", "PNC", "SCHW"}
ANALYST = re.compile(r"price target|price objective|\btarget to\b|upgrade|downgrade|initiat|maintains|reiterat|overweight|"
                     r"outperform|underweight|underperform|buy rating|neutral rating|\bPT\b", re.I)
SKIP = re.compile(r"market (forecast|size|report|analysis)|market strategy report|global market|market to (reach|hit)|"
                  r"business report|holiday and early closings|class action (deadline|reminder)|investor (alert|deadline)|"
                  r"shareholder alert|law (firm|offices)|rosen|pomerantz|levi & korsinsky", re.I)


def short_name(name: str) -> str:
    n = re.sub(r"^the\s+", "", name.strip(), flags=re.I)
    return re.sub(r"\s+and$", "", re.sub(LEGAL, "", n, flags=re.I).strip(" ,.&"))


def names_for(ticker: str, name: str) -> list[str]:
    return ALIAS.get(ticker) or [short_name(name)]


def matcher(ticker: str, name: str) -> re.Pattern:
    if ticker in SPECIAL:
        return re.compile(SPECIAL[ticker])
    base = ticker.split("-")[0]
    parts = []
    for n in names_for(ticker, name):
        core = rf"(?<![\w&]){re.escape(n)}(?![\w&])"
        parts.append(core if n in ORDINARY or len(n) < 5 else rf"(?i:{core})")
    parts.append(rf"\(\s*(?:[A-Za-z]+\s*:\s*)?{re.escape(base)}(?:[.\-][A-B])?\s*\)")
    if len(base) >= 3 and ticker not in WORDY:
        parts.append(rf"(?<![\w$]){re.escape(base)}(?!\w)")
    return re.compile("|".join(parts))


def is_about(ticker: str, pattern: re.Pattern, title: str) -> bool:
    m = pattern.search(title)
    if not m or SKIP.search(title):
        return False
    if ticker == "KO" and re.search("Europacific|HBC|Consolidated|FEMSA", title):
        return False
    if ticker == "HON" and "Honeywell Aerospace" in title:
        return False
    if ticker in BROKERS and re.search(r"\b(says?|sees?|calls|names|expects|thinks|picks|strategists?|analysts?|economists?|ETF|totally wrong)\b", title, re.I):
        return False  # the bank is commenting on something else
    if ticker in BROKERS and ANALYST.search(title):  # "Illinois Tool Works falls after JPMorgan downgrade"
        return bool(re.search(r"(?:\bon|\bof|\bfor|upgrades|downgrades|initiates)\s+(?:the\s+)?$", title[:m.start()], re.I))
    return True


# ---------------------------------------------------------------- how does it sound?
UP = r"(?:rise|rises|rising|rose|gain|gains|gained|climb|climbs|jump|jumps|jumped|surge|surges|surged|soar|soars|soared|rally|rallies|rallied|pops|leaps|spikes|advances|rebounds?|outperforms?|ascends?|outpaces?)"
DOWN = r"(?:fall|falls|fell|falling|drop|drops|dropped|slide|slides|slid|slip|slips|slipped|sink|sinks|sank|plunge|plunges|plunged|tumble|tumbles|tumbled|decline|declines|declined|slump|slumps|slumped|crash|crashes|crashed|dips|retreats|underperforms?|trails)"
P = [(re.compile(rx, re.I), w) for rx, w in [
    (r"\bupgrad(e|es|ed)\b(?!.*pushback)", .8), (r"\bdowngrad(e|es|ed)\b", -.8),
    (r"(raises?|lifts?|boosts?|hikes?|increases?|ups)\b.{0,40}\b(price )?(target|objective)", .5),
    (r"(cuts?|lowers?|trims?|slashes?|reduces?)\b.{0,40}\b(price )?(target|objective)", -.5),
    (r"initiat\w*.*\b(buy|outperform|overweight)\b", .5), (r"initiat\w*.*\b(sell|underperform|underweight)\b", -.6),
    (r"\btop (pick|buy|idea)\b|\bbest idea", .4), (r"\bbullish\b|\bbulls?\b(?! market)", .3), (r"\bbearish\b|\bbears?\b(?! market)", -.4),
    (r"\b(beats?|tops?|topped|exceeds?|surpass\w*)\b.{0,40}\b(estimates?|expectations?|forecasts?|views|profit|revenue|eps)", .7),
    (r"\b(estimates?|expectations?|earnings|revenue)\b.{0,12}\b(beat|top)\b", .6),
    (r"\bmiss(es|ed)?\b", -.7), (r"\bfalls? short\b|\blags? (estimates|expectations)", -.6),
    (r"(raises?|lifts?|boosts?|hikes?|increases?|ups)\b.{0,30}\b(guidance|outlook|forecast|view)", .7),
    (r"(cuts?|lowers?|trims?|slashes?|withdraws?)\b.{0,30}\b(guidance|outlook|forecast|view)", -.8),
    (r"(raises?|hikes?|boosts?|increases?|lifts?)\b.{0,25}\bdividend|dividend (hike|increase|raise)", .45),
    (r"(cuts?|slashes?|suspends?)\b.{0,25}\bdividend|dividend cut", -.8), (r"\bbuybacks?\b|\brepurchase", .35),
    (r"\brecord (high|revenue|profit|quarter|sales|earnings|results|orders|backlog)", .6),
    (r"\b(all-time|52-week) high", .45), (r"\b(52-week low|lowest since|multi-year low|worst (day|week|month|year))", -.5),
    (r"\bstrong(er|est)?\b|\brobust\b|\bstellar\b|\bblowout\b|\bsolid\b|\bwinner\b|\bbacklog grow\w*|\bdemand (surg|soar|boom|outpac)\w*", .35),
    (r"\b(exceeds?|beats?|tops?|outpaces?) (the )?(broader )?market", .25), (r"\bends?\b.{0,25}\bpartnership", -.5),
    (r"\bhits?\b.{0,40}\bshares\b|\bhit by\b|\bcyber ?attack\w*", -.5), (r"\bweak(er|ness|ens?)?\b|\bsoft(er|ness)?\b|\bsluggish\b", -.4),
    (r"\bdisappoint\w*|\bwarns?\b|\bwarning\b", -.55), (r"\bundervalued\b|\bcheap\b|\bbargain\b", .3),
    (r"\bovervalued\b|\btoo expensive\b|\bbubble\b|\bpriced in\b", -.3), (r"\b\d+% upside\b|\bupside\b", .3), (r"\bdownside\b", -.35),
    (r"\blawsuits?\b|\bsues?\b|\bsued\b|\bprobes?\b|\binvestigat\w+|\bantitrust\b|\bfraud\b|\bclass action\b|\bsubpoena\w*", -.6),
    (r"\bfined?\b|\bpenalt(y|ies)\b|\brecalls?\b|\bban(s|ned)?\b|\bhack(ed)?\b|\bdata breach\b|\bboycott", -.55),
    (r"\blayoffs?\b|\bjob cuts?\b|\bcuts? \d[\d,]* jobs", -.35), (r"\bresigns?\b|\bsteps? down\b|\bousted\b|\bdeparts?\b", -.35),
    (r"\bFDA (approv|clear|grant|priority)\w*|\b(wins?|gets?|receives?|secures?)\b.{0,25}\bapproval|\bpositive (data|results|trial)", .6),
    (r"\bFDA (reject|delay|warn)\w*|\btrial (fail|halt)\w*|\bfails?\b|\bsetback\b", -.65),
    (r"\b(wins?|awarded|secures?|lands?|bags?)\b", .4), (r"\bpartner(s|ed|ship)?\b|\bcollaborat\w+|\bsigns?\b", .2),
    (r"\bexpands?\b|\blaunch(es|ed)?\b|\bunveils?\b|\baccelerat\w+|\bgrowth\b|\bmomentum\b|\btailwinds?\b", .2),
    (r"\bheadwinds?\b|\brisks?\b|\bconcerns?\b|\bfears?\b|\bworr(y|ies|ied)\b|\bpressures?\b|\bchallenges?\b|\bstruggl\w+|\bscare\b", -.3),
    (r"\bstock (offering|sale)\b|\bdilut\w+|\binsider sell\w*|\bCEO .*\bsold\b", -.25), (r"\bshort(s|ed)? (seller|report)\b|\bnow short\b", -.5),
    (r"\btariffs?\b|\bshutdown\b|\bstrike\b(?! price)|\bdelays?\b|\bhalts?\b", -.3), (r"\bbankrupt\w*|\bdefault\b", -.8),
    (r"\boutages?\b|\bbooted\b|\bremoved from\b|\bsettlement\b|\bto pay \$|\bfully (priced|valued)\b|\binsiders? (cash out|sell\w*|sold|dump\w*)", -.35),
    (r"\bas a buy\b|\bdoubles?\b|\bjoins? (the )?(nasdaq|s&p|dow)\w*", .3), (r"\bmoves? [-−–]\d", -.25),
    (r"\b(another|new|closed? at|hits?|set) (a )?records?\b|\brecord close\b", .4),
    (r"\bturnaround\b|\brecover(y|s|ing)\b|\bcomeback\b", .25), (r"\bflop\b|\btrouble\b|\bcrisis\b|\bcollapse", -.6),
]]
PCT_UP = re.compile(rf"\b(?:{UP}|up|higher)\b(?:\s+(?:by|about|over|nearly|more than))?\s+(\d+(?:\.\d+)?)%|\b(\d+(?:\.\d+)?)%\s+(?:gain|rally|jump|surge|rise)", re.I)
PCT_DOWN = re.compile(rf"\b(?:{DOWN}|down|lower|off)\b(?:\s+(?:by|about|over|nearly|more than))?\s+(\d+(?:\.\d+)?)%|\b(\d+(?:\.\d+)?)%\s+(?:drop|loss|decline|fall|slide|plunge|off)", re.I)
MOVE_UP = re.compile(rf"(?:\b(?:stocks?|shares?)\b.{{0,25}}\b|\)\s+(?:stock\s+)?){UP}\b", re.I)
MOVE_DOWN = re.compile(rf"(?:\b(?:stocks?|shares?)\b.{{0,25}}\b|\)\s+(?:stock\s+)?){DOWN}\b", re.I)
TO_FROM = re.compile(r"to \$?([\d,]+(?:\.\d+)?)\s*(?:\w+\s+)?from \$?([\d,]+(?:\.\d+)?)", re.I)
LISTY = re.compile(r"\b(\d+|two|three|four|five|ten)\b.{0,30}\b(stocks?|etfs?|dividend|companies|names|picks)\b|\bvs\.?\b|\bversus\b|which (stock|is)|better buy|\bor\b.*\?", re.I)


AFTER = r"^[’'s)\s,]{0,4}(?:stocks?|shares)?\s*(?:just\s+)?"
LEAD_UP, LEAD_DOWN = re.compile(AFTER + UP + r"\b", re.I), re.compile(AFTER + DOWN + r"\b", re.I)


def tone(title: str, about: re.Pattern | None = None) -> float:
    """-1 (bad news) to +1 (good news). 0 means neutral or no recognisable signal."""
    s = 0.0
    m = about.search(title) if about else None
    rest = title[m.end():] if m else ""
    if m:  # company names contain words like Partners, Target and Progressive
        title = about.sub("It", title)
    title = re.sub(r"\b\d+(?:\.\d+)?% off (?:its|their|the) (?:\S+ )?high", "", title, flags=re.I)
    tf = TO_FROM.search(title)
    if tf and re.search("target|objective", title, re.I):
        new, old = (float(x.replace(",", "")) for x in tf.groups())
        if old > 0:
            chg = new / old - 1
            s += 0.0 if abs(chg) < .005 else (0.25 + min(.5, abs(chg) * 2.5)) * (1 if chg > 0 else -1)
    else:
        for rx, w in P:
            if rx.search(title):
                s += w
    up, down = PCT_UP.search(title), PCT_DOWN.search(title)
    if up:
        s += .15 + min(.5, float(up.group(1) or up.group(2)) / 25)
    elif MOVE_UP.search(title) or LEAD_UP.search(rest):
        s += .3
    if down:
        s -= .15 + min(.5, float(down.group(1) or down.group(2)) / 25)
    elif MOVE_DOWN.search(title) or LEAD_DOWN.search(rest):
        s -= .3
    if title.rstrip().endswith("?"):
        s *= .5
    if LISTY.search(title):
        s *= .4
    return max(-1.0, min(1.0, s))


def shorten(title: str, words: int = 13) -> str:
    """Headlines are shown shortened, with a link to the publisher."""
    w = title.split()
    return title if len(w) <= words else " ".join(w[:words]).rstrip(" ,;:—–-") + "…"


def news_reading(ticker: str, name: str, items: list[dict], now: float | None = None, days: int = 21, keep: int = 8) -> dict:
    now = now or time.time()
    pat = matcher(ticker, name)
    seen, rows = set(), []
    for n in items or []:
        title = (n.get("title") or "").strip()
        ts = n.get("providerPublishTime") or 0
        age = (now - ts) / 86400
        key = re.sub(r"\W+", "", title.lower())[:70]
        if not title or key in seen or age > days or not is_about(ticker, pat, title):
            continue
        seen.add(key)
        s = tone(title, pat)
        lead = pat.search(title).start() < 45
        w = .5 ** (max(age, 0) / 7) * (1 if lead else .6) * (.35 if abs(s) < .05 else 1)
        rows.append((ts, s, w, title, n.get("publisher") or "", n.get("link") or ""))
    if not rows:
        return {"tone": None, "n": 0, "pos": 0, "neg": 0, "items": []}
    wsum = sum(r[2] for r in rows)
    score = sum(r[1] * r[2] for r in rows) / (wsum + .6)  # the .6 pulls thinly covered stocks toward neutral
    rows.sort(key=lambda r: -r[0])
    return {"tone": round(max(-100, min(100, score * 180))), "n": len(rows),
            "pos": sum(r[1] > .1 for r in rows), "neg": sum(r[1] < -.1 for r in rows),
            "items": [{"t": r[0], "s": round(r[1], 2), "h": shorten(r[3]), "p": r[4], "u": r[5]} for r in rows[:keep]]}


# ---------------------------------------------------------------- analysts, shorts, blend
def clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


GRADES = (r"strong buy|buy|sector outperform|outperform|overweight|accumulate|neutral|hold|equal[- ]?weight|market perform|"
          r"sector perform|peer perform|in[- ]line|perform|underperform|underweight|reduce|sell")
CALL = re.compile(r"^(?P<firm>[A-Z][^,:]{1,40}?)\s+(?:adjusts|raises|lifts|boosts|hikes|increases|cuts|lowers|trims|reduces|slashes)\b"
                  r".*?\btarget\b.*?\bto\s+\$(?P<new>[\d,]+(?:\.\d+)?)\s+from\s+\$(?P<old>[\d,]+(?:\.\d+)?)", re.I)
RATE = re.compile(rf"^(?P<firm>[A-Z][^,:]{{1,40}}?)\s+(?P<act>upgrades|downgrades|initiates|reinstates|starts|resumes)\s+.+?\s+(?:to|at|with)\s+(?:an?\s+)?"
                  rf"(?P<to>{GRADES})\b", re.I)


def calls_from_headlines(ticker: str, name: str, items: list[dict]) -> list[dict]:
    """Target and rating changes reported in headlines. Yahoo's own list of them can run weeks behind."""
    pat, out = matcher(ticker, name), []
    for n in items or []:
        title, ts = (n.get("title") or "").strip(), n.get("providerPublishTime") or 0
        if not is_about(ticker, pat, title):
            continue
        c, r = CALL.search(title), RATE.search(title)
        num = lambda x: float(x.replace(",", ""))
        if c:
            tail = re.search(rf"\b({GRADES})\b(?: rating)?", title[c.end():], re.I)
            out.append({"epochGradeDate": ts, "firm": c["firm"], "toGrade": tail[1].title() if tail else "", "fromGrade": "",
                        "action": "main", "currentPriceTarget": num(c["new"]), "priorPriceTarget": num(c["old"])})
        elif r:
            pt = re.search(r"\$([\d,]+(?:\.\d+)?)", title)
            act = {"upgrades": "up", "downgrades": "down"}.get(r["act"].lower(), "init")
            out.append({"epochGradeDate": ts, "firm": r["firm"], "toGrade": r["to"].title(), "fromGrade": "", "action": act,
                        "currentPriceTarget": num(pt[1]) if pt else None, "priorPriceTarget": None})
    return out


def merge_calls(*lists: list[dict]) -> list[dict]:
    """Newest first, one entry per firm and week."""
    seen, out = set(), []
    for h in sorted((h for x in lists for h in x), key=lambda h: -(h.get("epochGradeDate") or 0)):
        firm = re.sub(r"[^a-z]", "", (h.get("firm") or "").lower())[:7]
        week = int((h.get("epochGradeDate") or 0) // (7 * 86400))
        if firm and not {(firm, week), (firm, week + 1)} & seen:
            seen.add((firm, week))
            out.append(h)
    return out


CALL_DAYS = 60


def analyst_reading(quote: dict, price: float, extra_calls: list[dict] | None = None, now: float | None = None) -> dict:
    now = now or time.time()
    fin = quote.get("financialData") or {}
    trend = {t["period"]: t for t in (quote.get("recommendationTrend") or {}).get("trend", [])}
    cur, old = trend.get("0m") or {}, trend.get("-3m") or {}
    buy, hold, sell = (cur.get("strongBuy", 0) + cur.get("buy", 0), cur.get("hold", 0), cur.get("sell", 0) + cur.get("strongSell", 0))
    n0 = buy + hold + sell
    n3 = sum(old.get(k, 0) for k in ("strongBuy", "buy", "hold", "sell", "strongSell"))
    hist = quote.get("upgradeDowngradeHistory") or []
    if isinstance(hist, dict):
        hist = hist.get("history") or []
    hist = merge_calls(hist, extra_calls or [])
    recent = [h for h in hist if now - h.get("epochGradeDate", 0) <= CALL_DAYS * 86400]
    ups = sum(h.get("action") == "up" for h in recent)
    downs = sum(h.get("action") == "down" for h in recent)
    raises = cuts = 0
    for h in recent:
        a, b = h.get("currentPriceTarget") or 0, h.get("priorPriceTarget") or 0
        raises += bool(b and a > b * 1.001)
        cuts += bool(b and a < b * .999)
    mean, target = fin.get("recommendationMean"), fin.get("targetMeanPrice")
    upside = target / price - 1 if target and price else None
    parts = []
    if mean:
        parts.append((.35, clip((2.2 - mean) / .8)))
    if upside is not None:
        parts.append((.30, clip((upside - .10) / .25)))
    moves = raises + cuts + 2 * (ups + downs)
    if moves:
        parts.append((.35, clip((raises - cuts + 2 * (ups - downs)) / max(4, moves))))
    score = round(100 * sum(w * v for w, v in parts) / sum(w for w, _ in parts)) if parts else None
    return {"score": score, "mean": mean, "buy": buy, "hold": hold, "sell": sell,
            "buy_share": round(buy / n0, 3) if n0 else None,
            "buy_share_3m": round((old.get("strongBuy", 0) + old.get("buy", 0)) / n3, 3) if n3 else None,
            "target": target, "target_lo": fin.get("targetLowPrice"), "target_hi": fin.get("targetHighPrice"),
            "upside": round(upside, 4) if upside is not None else None, "n": fin.get("numberOfAnalystOpinions"),
            "raises": raises, "cuts": cuts, "ups": ups, "downs": downs,
            "recent": [{"t": h.get("epochGradeDate"), "firm": h.get("firm"), "to": h.get("toGrade"), "from": h.get("fromGrade"),
                        "act": h.get("action"), "pt": h.get("currentPriceTarget") or None, "prev": h.get("priorPriceTarget") or None}
                       for h in hist[:6]]}


def short_reading(quote: dict) -> dict:
    k = quote.get("defaultKeyStatistics") or {}
    pct, now_, prev = k.get("shortPercentOfFloat"), k.get("sharesShort"), k.get("sharesShortPriorMonth")
    chg = now_ / prev - 1 if now_ and prev else None
    if pct is None:
        return {"score": None, "pct": None, "days": k.get("shortRatio"), "chg": chg, "asof": k.get("dateShortInterest")}
    if pct < .001:  # Yahoo shows a few thousand shares short for some of the largest companies: a gap in its data
        return {"score": None, "pct": None, "days": None, "chg": None, "asof": None}
    level = clip((pct - .025) / .06)
    move = clip((chg or 0) / .35)
    return {"score": round(-100 * (.7 * level + .3 * move)), "pct": round(pct, 4), "days": k.get("shortRatio"),
            "chg": round(chg, 3) if chg is not None else None, "asof": k.get("dateShortInterest")}


def blend(news: dict, analysts: dict, shorts: dict) -> int | None:
    """45% analysts, 40% headlines, 15% short interest. Missing parts drop out and the rest are re-weighted."""
    parts = [(.40 * min(1, news["n"] / 4), news["tone"]), (.45, analysts["score"]), (.15, shorts["score"])]
    parts = [(w, v) for w, v in parts if v is not None and w > 0]
    return round(sum(w * v for w, v in parts) / sum(w for w, _ in parts)) if parts else None
