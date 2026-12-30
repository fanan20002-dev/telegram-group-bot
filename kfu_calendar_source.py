"""Read King Faisal University's published calendars without executing publisher scripts."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import blake2s
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

DISTANCE_URL = "https://www.kfu.edu.sa/ar/Deans/E-Learning/Documents/Interactive_Calender/calander_1448_term.html"
GENERAL_URL = "https://www.kfu.edu.sa/ar/Deans/AdmissionRecordsDeanship/Documents/acadPlan/calender48/1448-2.html"
GENERAL_DATA = GENERAL_URL.rsplit("/", 1)[0] + "/data2.js"
BASE_EDITIONS = {"distance": "1448-1", "general": "1448-2"}
SOURCES = {"distance": DISTANCE_URL, "general": GENERAL_URL}
SOURCE_LABELS = {"distance": "التعلم الإلكتروني والتعليم عن بعد", "general": "التقويم الأكاديمي العام"}
SAUDI = timezone(timedelta(hours=3), "Asia/Riyadh")
NUMBERS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
DATE_PATTERN = r"(?<!\d)\d{4}[/\-]\d{1,2}[/\-]\d{1,2}(?!\d)"
COURSE_REGISTRATION = re.compile(r"(?:(?:بداية|نهاية)\s+)?فترة\s+تسجيل\s+المقررات")
MAX_BYTES = 2_000_000
STUDY_START = re.compile(r"^بداية\s+الدراس[ةه]\b")


def clean(value):
    return " ".join(re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", value).split()) if isinstance(value, str) else ""


class DistanceBlocks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = None
        self.blocks = {}
        self.text = []

    def handle_starttag(self, tag, raw_attrs):
        if tag != "script":
            return
        attrs = dict(raw_attrs)
        name = attrs.get("id") or ""
        if attrs.get("type") == "application/json" and re.fullmatch(r"events-data-term[0-9]+", name):
            if name in self.blocks:
                raise ValueError("Duplicate calendar block")
            self.active = name
            self.blocks[name] = []

    def handle_data(self, data):
        if self.active:
            self.blocks[self.active].append(data)
        else:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = None


def kfu_date(value):
    value = clean(value).translate(NUMBERS)
    if not re.fullmatch(DATE_PATTERN, value):
        raise ValueError("Invalid KFU date")
    year, month, day = map(int, re.split(r"[/\-]", value))
    if not 2000 <= year <= 2100:
        raise ValueError("Unexpected Gregorian year")
    return date(year, month, day)


def hijri_label(value):
    values = list(map(int, re.split(r"[/\-]", value)))
    y, m, d = values
    if not (1400 <= y <= 1550 and 1 <= m <= 12 and 1 <= d <= 30):
        raise ValueError("Unexpected Hijri date")
    return f"{y:04d}/{m:02d}/{d:02d}"


def stamped(day, hour=0):
    return int(datetime.combine(day, time(hour), tzinfo=SAUDI).timestamp())


def event(source, scope, title, start, end, mapped, start_hour=None, end_hour=None, identity=None):
    if not title or end < start:
        raise ValueError("Invalid calendar event")
    start_unix = stamped(start, start_hour or 0)
    end_unix = stamped(end + timedelta(days=1)) if end_hour is None else stamped(end, end_hour)
    if end_unix <= start_unix:
        raise ValueError("Inverted calendar event times")
    key = blake2s(f"{source}|{scope}|{title if identity is None else identity}".encode(), digest_size=12).hexdigest()
    return {"id": f"{source}-{key}", "source": source, "title": title,
            "start": start_unix, "end": end_unix,
            "startDate": start.isoformat(), "endDate": end.isoformat(),
            "startHijri": mapped.get(start), "endHijri": mapped.get(end),
            "startTimed": start_hour is not None, "endTimed": end_hour is not None,
            "url": SOURCES[source]}


def normalize_event(item):
    """The distance feed gives study-start a hidden span; it is a dated milestone."""
    if item["source"] == "distance" and STUDY_START.match(item["title"]):
        return dict(item, point=True, endDate=item["startDate"],
                    end=stamped(date.fromisoformat(item["startDate"])+timedelta(days=1)),
                    endHijri=item.get("startHijri"), endTimed=False)
    return item


def distance_events(html):
    parser = DistanceBlocks()
    parser.feed(html)
    parser.close()
    if not parser.blocks:
        raise ValueError("Missing calendar data blocks")
    notes = clean(" ".join(parser.text))
    year_match=re.search(r"التقويم الزمني للعام الجامعي\s+(14[0-9]{2})",notes.translate(NUMBERS))
    year=year_match[1] if year_match else "1448"
    six_pm = "تبدأ فترات التسجيل للمقررات الساعة السادسة مساء وتنتهي السادسة مساء" in notes
    mapped = {}
    rows = []
    deadlines = {}
    for term, buffers in parser.blocks.items():
        payload = json.loads("".join(buffers))
        groups = payload.get("groups")
        if not isinstance(groups, list):
            raise ValueError("Missing KFU calendar groups")
        for group in groups:
            source_dates = re.findall(DATE_PATTERN, clean(group.get("dateLabel")).translate(NUMBERS))
            if len(source_dates) != 2:
                raise ValueError("Missing official heading dates")
            group_date = kfu_date(source_dates[0])
            label = hijri_label(source_dates[1])
            if group_date in mapped and mapped[group_date] != label:
                raise ValueError("Conflicting official Hijri dates")
            mapped[group_date] = label
            events = group.get("events")
            if not isinstance(events, list):
                raise ValueError("Missing KFU date events")
            for row in events:
                title = clean(row.get("desc"))
                if not title or not (row.get("start") or row.get("end")):
                    raise ValueError("KFU event title or date missing")
                start = kfu_date(row["start"]) if row.get("start") else kfu_date(row["end"])
                end = kfu_date(row["end"]) if row.get("end") else start
                # An explicit deadline in its own dated calendar heading can
                # corroborate an otherwise impossible hidden start-row range.
                if start == end == group_date and title.startswith("آخر موعد لتقديم "):
                    activity = title.removeprefix("آخر موعد لتقديم ")
                    deadlines.setdefault((term, activity), set()).add(group_date)
                reg = bool(six_pm and COURSE_REGISTRATION.match(title))
                start_hour = 18 if reg and (start != end or title.startswith("بداية")) else None
                end_hour = 18 if reg and (start != end or title.startswith("نهاية") or start_hour is None) else None
                rows.append((term, title, start, end, start_hour, end_hour))
    result = {}
    for term, title, start, end, start_hour, end_hour in rows:
        if end < start and title.startswith("بداية تقديم "):
            activity = title.removeprefix("بداية تقديم ")
            possible = deadlines.get((term, activity), set())
            # Only repair a one-year typo when the same calendar explicitly
            # publishes that exact activity's deadline on the same month/day.
            # Otherwise reject rather than invent a date.
            if len(possible) == 1:
                confirmed = next(iter(possible))
                if confirmed >= start and confirmed.year == end.year + 1 and (
                        confirmed.month, confirmed.day) == (end.month, end.day):
                    end = confirmed
        item = normalize_event(event("distance", term, title, start, end, mapped, start_hour, end_hour))
        item["edition"]=f"{year}-{term.rsplit('term',1)[-1]}"
        if year!="1448":
            item["id"]=f"{year}-{item['id']}"
        if item["id"] in result and result[item["id"]] != item:
            raise ValueError("Ambiguous KFU calendar event identity")
        result[item["id"]] = item
    return list(result.values())


# Parse only a literal array assignment. Strings are handled as JSON and comments
# are discarded as lexical tokens; no JavaScript is ever evaluated.
GENERAL_TOKEN = re.compile(r'\s+|//[^\r\n]*|/\*[\s\S]*?\*/|"(?:[^"\\\x00-\x1f]|\\.)*"|[A-Za-z_$][\w$]*|\d+|[][{}=:;,]')
GENERAL_KEYS = {"appointEn", "appoint", "from", "to", "fromH", "toH", "act"}


def general_events(js, page_url=GENERAL_URL):
    tokens = []
    pos = 0
    while pos < len(js):
        token = GENERAL_TOKEN.match(js, pos)
        if not token:
            raise ValueError("Unsupported KFU calendar data format")
        word = token[0]
        pos = token.end()
        if not word.isspace() and not word.startswith(("//", "/*")):
            tokens.append(word)
    if tokens[:4] != ["const", "calendarData", "=", "["] or tokens[-2:] != ["]", ";"]:
        raise ValueError("Missing official calendar assignment")
    parts = ["["]
    for i, token in enumerate(tokens[4:-1], 4):
        if token == "," and tokens[i+1] in ("]", "}"):
            continue
        if token in GENERAL_KEYS and tokens[i+1] == ":":
            parts.append(json.dumps(token))
        elif token in ("{", "}", ":", ",", "]") or token.startswith('"') or token.isdecimal():
            parts.append(token)
        else:
            raise ValueError("Unsupported KFU calendar literal")
    rows = json.loads("".join(parts))
    edition=urlparse(page_url).path.rsplit("/",1)[-1].removesuffix(".html")
    result = {}
    for row in rows:
        start, end = kfu_date(row.get("from")), kfu_date(row.get("to"))
        start_hijri = hijri_label(clean(row.get("fromH")).translate(NUMBERS))
        end_hijri = hijri_label(clean(row.get("toH")).translate(NUMBERS))
        if start == end and start_hijri != end_hijri:
            raise ValueError("Inconsistent Hijri date")
        item = event("general", edition, clean(row.get("appoint")), start, end,
                     {start: start_hijri, end: end_hijri})
        item.update(url=page_url,edition=edition)
        if item["id"] in result and result[item["id"]] != item:
            raise ValueError("Ambiguous academic event identity")
        result[item["id"]] = item
    return list(result.values())


def parse_events(html, source="distance", page_url=GENERAL_URL):
    if len(html) > MAX_BYTES:
        raise ValueError("Oversized KFU calendar")
    if source not in SOURCES:
        raise ValueError("Unknown KFU calendar source")
    result = distance_events(html) if source == "distance" else general_events(html,page_url)
    if not result:
        raise ValueError("Empty KFU calendar")
    return sorted(result, key=lambda e: (e["start"], e["end"], e["id"]))


def authorized_url(url):
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.netloc == "www.kfu.edu.sa"


class KfuRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not authorized_url(newurl):
            raise ValueError("Unexpected KFU calendar redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url):
    if not authorized_url(url):
        raise ValueError("Unexpected KFU host")
    with build_opener(KfuRedirect()).open(Request(url, headers={"User-Agent": "KFU Calendar Reader/1.0", "Cache-Control": "no-cache", "Pragma": "no-cache"}), timeout=12) as response:
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Oversized KFU response")
        return raw.decode("utf-8-sig")


def fetch_source(source_id, page_url=None):
    page_url=page_url or SOURCES[source_id]
    if source_id=="distance":
        records=parse_events(download(page_url),source_id)
        if page_url!=DISTANCE_URL:
            year=re.search(r"calander_(14[0-9]{2})_term\.html$",page_url)
            if not year or not all(e["edition"].startswith(year[1]+"-") for e in records):
                raise ValueError("Download does not identify the advertised distance calendar")
        return [dict(e,url=page_url) for e in records]
    edition=re.search(r"/(14[0-9]{2})-([1-3])\.html$",page_url)
    if not edition:
        raise ValueError("Invalid general calendar page")
    filename="data"+edition[2]+".js"
    if page_url!=GENERAL_URL:
        page=download(page_url)
        if "التقويم الأكاديمي" not in page or edition[1] not in page.translate(NUMBERS):
            raise ValueError("Not an official calendar publication")
        linked=re.search(r"""<script\b[^>]*\bsrc\s*=\s*["'](?:\./)?(data[0-9]{0,2}\.js)["']""",page,re.I)
        if not linked:
            raise ValueError("Missing official calendar data script")
        filename=linked[1]
    url=page_url.rsplit("/",1)[0]+"/"+filename
    return parse_events(download(url),source_id,page_url)


def next_sources(source_id, edition):
    """Only public official sibling calendar names, following the current URLs."""
    year,term=map(int,edition.split("-"))
    if source_id=="distance":
        return [DISTANCE_URL.replace("_1448_",f"_{year+1}_")]
    base=GENERAL_URL.rsplit("/",2)[0]
    scope=[(year,term+1)] if term<3 else []
    return [f"{base}/calender{y%100:02d}/{y}-{n}.html" for y,n in scope+[(year+1,1)]]


def fetch_events():
    return sorted((e for source in SOURCES for e in fetch_source(source)), key=lambda e: (e["start"], e["end"], e["id"]))
