from collections import Counter
from datetime import datetime, timezone
from html import escape
from ipaddress import IPv6Address
from pathlib import Path
import re
import unicodedata

labels = {'done':'Done', 'doing':'In progress', 'waiting':'Waiting', 'pending':'Pending', 'skipped':'Skipped for now'}
baseline = frozenset(Path(__file__).with_name('roadmap.ids').read_text(encoding='ascii').splitlines())
private = re.compile(
    r'https?://|@|(?:\d+\.){3}\d+|\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b|cfut_|ssh-(?:ed25519|rsa)|'
    r'private key|[a-z0-9_=-]{32,}|(?:password|passwd|secret|api[ _-]?key|token|authorization|username)'
    r'\s*[:=]|\bbearer\s+\S+|(?:/home/|/root/|/var/lib/)|\b(?:BEGIN|END) OPENSSH',
    re.I,
)


def safe_line(line):
    if len(line) > 1024 or not line.isprintable():
        return False
    normalized = unicodedata.normalize('NFKC', line)
    if private.search(normalized):
        return False
    for candidate in re.findall(r'[0-9a-f:]*:[0-9a-f:]*:[0-9a-f:]*', normalized, re.I):
        try:
            IPv6Address(candidate)
        except ValueError:
            continue
        return False
    return True


def render(file):
    return render_text(file.read_text(encoding='utf-8'), file.stat().st_mtime)


def render_text(text, modified, previous=()):
    categories, ids = {}, set()
    totals = Counter()
    group = None
    for line in text.rstrip('\n').split('\n'):
        if not safe_line(line):
            raise ValueError('Check for private or non-public data')
        if line.startswith('# '):
            group = escape(line[2:].strip())
            if not group or group in categories:
                raise ValueError('Invalid category')
            categories[group] = []
            continue
        key, state, title, note = line.split('|')
        if (not group or key in ids or not re.fullmatch('[a-z][a-z0-9-]*',key)
                or state not in labels or not title.strip() or not note.strip()):
            raise ValueError('Invalid milestone')
        ids.add(key)
        categories[group].append((key, state, escape(title), escape(note)))
        totals[state] += 1
    if (len(categories)<11 or not baseline or not baseline.issubset(ids)
            or not set(previous).issubset(ids) or not all(categories.values())):
        raise ValueError('Incomplete milestone list')
    count = len(ids)
    stamp = datetime.fromtimestamp(modified, timezone.utc).strftime('%d %b %Y')
    buttons = ''.join(f'<button data-filter="{k}" aria-pressed="false"><i></i>{v} <b>{totals[k]}</b></button>' for k,v in labels.items())
    options = ''
    sections = ''
    for n,(heading,items) in enumerate(categories.items(),1):
        options += f'<option value="{n}">{heading}</option>'
        entries = ''
        for j,(key,state,title,note) in enumerate(items,1):
            entries += f'''<li id="step-{key}" data-state="{state}"><a class="num" href="#step-{key}" aria-label="Step {n:02}.{j:02}: {title}">{n:02}.{j:02}</a><div><h3>{title}</h3><p>{note}</p></div><span class="badge"><i></i>{labels[state]}</span></li>'''
        sections += f'''<section data-group="{n}"><h2><span>{n:02}</span> {heading}<b>{sum(s=="done" for _,s,_,_ in items)} of {len(items)} done</b></h2><ol>{entries}</ol></section>'''
    return f'''<div class="wrap tracker">
<div class="lead"><small>Project tracker · {stamp}</small><h1>Launch roadmap</h1>
<p>Follow {count} steps across {len(categories)} areas, from private testing to mainnet. Each status applies to the work described. Mainnet has no announced launch date.</p>
<a class="text" href="https://meglabit.org/status">Read the regional test report ↗</a></div>
<div class="controls" hidden>
<div class="filters" role="group" aria-label="Filter by status"><button data-filter="all" aria-pressed="true">All steps <b>{count}</b></button>{buttons}</div>
<div class="tools"><input type="search" placeholder="Search steps, e.g. wallet" aria-label="Search steps"><select aria-label="Choose project area"><option value="">All project areas</option>{options}</select><button id="reset">Clear filters</button></div>
<output aria-live="polite"></output></div>
<details class="key"><summary>What the statuses mean</summary><p>Done means the stated check passed or the work was delivered. In progress means work has started. Waiting means an external input or approval is needed. Pending means the step is planned. Skipped for now means it was deliberately deferred.</p><p>This checklist reflects recorded project updates. Counts describe tasks, not the time remaining until launch.</p></details>
{sections}</div>'''
