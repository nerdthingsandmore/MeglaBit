"""Shared HTML wrapper for the static site and the isolated checklist renderer."""
from urllib.parse import quote
from site_assets import UI_CSS, UI_SCRIPT, UI_SCRIPT_PIN

site='https://meglabit.org/'
status=site+'status'
logo = ('<picture><source media="(prefers-reduced-motion: reduce)" '
        'srcset="/coin-v3.webp" width="1254" height="1254">'
        '<img src="/meglabit-animated-v1.webp" alt="" width="768" height="768" decoding="async" fetchpriority="high"></picture>')
brand=f'<a class="brand" href="{site}"><img src="/icon-192-v1.png" alt="" width="192" height="192" decoding="async">MeglaBit</a>'
nav_items=[('testing','Testing'),('network','Network'),('mining','Mining'),('developers','Developers'),('roadmap','Roadmap'),('#issuance','Issuance'),('#faq','FAQ')]
nav_links=''.join(f'<a href="{site}{path}">{label}</a>' for path,label in nav_items)
nav='<nav class="main-nav" aria-label="Main">'+nav_links+'</nav>'
mobile_nav='<details class="mobile-menu"><summary>Menu</summary><nav aria-label="Mobile">'+nav_links+'</nav></details>'
def icon(d):
    return f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="{d}"/></svg>'
arrow=icon('M4 12h16m-7-7 7 7-7 7')
pulse=icon('M2 12h5l3-8 4 16 3-8h5')
share_pin = 'sha256-3LhenXCidJK3mKlB1eDD5Heo9vmtC7pwrJKKlY2wu1Q='
share_icon = icon('M12 15V3m-5 5 5-5 5 5M6 11H4v10h16V11h-2')
share_button = (f'<button class="share-open" type="button" popovertarget="share-sheet" '
                f'aria-label="Share this page" title="Share this page">{share_icon}</button>')
previews = {
    'testing': ('home', 'MeglaBit coin and the words Peer-to-peer digital cash'),
    'developers': ('home', 'MeglaBit coin and the words Peer-to-peer digital cash'),
    'mining': ('home', 'MeglaBit coin and the words Peer-to-peer digital cash'),
    'guide': ('home', 'MeglaBit coin and the words Peer-to-peer digital cash'),
    'index': ('home', 'MeglaBit coin and the words Peer-to-peer digital cash'),
    'network': ('status', 'MeglaBit coin and private network test results'),
    'roadmap': ('roadmap', 'MeglaBit coin and launch roadmap'),
    'status': ('status', 'MeglaBit coin and private network test results'),
}


def share_sheet(name, url, title):
    heading = {'testing':'Share testing guide','developers':'Share developer guide','mining':'Share mining guide','guide':'Share launch guide','index':'Share MeglaBit','network':'Share network map','roadmap':'Share roadmap','status':'Share network status'}[name]
    encoded = quote(url, safe='')
    subject = quote(title, safe='')
    body = quote(title+' '+url, safe='')
    channels = (
        ('whatsapp', 'WhatsApp', 'https://wa.me/?text='+body,
         icon('M20.8 12a8.8 8.8 0 1 0-16.4 4.4L3 21l4.8-1.4A8.8 8.8 0 0 0 20.8 12ZM8.7 7.8q-.9.6-.6 2.2c.7 3.1 4.4 6.2 6.7 6.1q1.7 0 1.7-1.9l-2.5-1.3-1.1 1.2q-2.1-1.2-3-3l1-1.2-1.1-2.3Z')),
        ('telegram', 'Telegram', 'https://t.me/share/url?url='+encoded+'&amp;text='+subject,
         icon('m2 11 19-8-3.5 18-7.2-6.3L16 8l-8 5zM8 13l1.5 6 3-2.3')),
        ('x', 'X', 'https://twitter.com/intent/tweet?url='+encoded+'&amp;text='+subject,
         icon('M3 3h5.5L21 21h-5.5zM20 3l-7 8M4 21l7-8')),
        ('email', 'Email', 'mailto:?subject='+subject+'&amp;body='+encoded,
         icon('M2 5h20v14H2zM2 5l10 8L22 5')),
    )
    choices = ''.join(f'<a class="share-{key}" href="{target}" target="_blank" '
                      f'rel="noopener noreferrer nofollow" aria-label="Share via {label}">{art}{label}</a>'
                      for key,label,target,art in channels)
    return f'''<div popover="auto" id="share-sheet" role="dialog" aria-labelledby="share-title">
<div class="share-heading"><h2 id="share-title">{heading}</h2>
<button class="share-close" type="button" popovertarget="share-sheet" popovertargetaction="hide" aria-label="Close share menu">{icon('M5 5l14 14M5 19 19 5')}</button></div>
<div class="share-channels">{choices}</div>
<div class="share-options"><div class="share-link">
<input readonly aria-label="Page link" value="{url}">
<button type="button" class="copy-link" hidden>{icon('M8 8h12v13H8zM15 5V3H3v13h2')}<span>Copy link</span></button></div>
<button type="button" class="device-share" hidden>{share_icon}More sharing options</button>
<p role="status"></p></div></div>'''


def social_metadata(name, url, title, desc):
    card, alt = previews[name]
    image = site+'share-'+card+'-v1.jpg'
    return f'''<meta property="og:type" content="website"><meta property="og:site_name" content="MeglaBit">
<meta property="og:title" content="{title}"><meta property="og:url" content="{url}">
<meta property="og:description" content="{desc}"><meta property="og:image" content="{image}">
<meta property="og:image:type" content="image/jpeg"><meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630"><meta property="og:image:alt" content="{alt}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{desc}"><meta name="twitter:image" content="{image}">
<meta name="twitter:image:alt" content="{alt}">'''


def html_page(name,title,desc,body):
    url=site if name=='index' else site+name
    extra='<link rel="stylesheet" href="/tracker-v1.css"><script defer src="/tracker-v1.js" integrity="sha256-Hk//J250Rz4Rk63dahWS3ZvrN90pKCJoYsdd4XmRI78="></script>' if name=='roadmap' else ''
    navigation=(nav+mobile_nav).replace(f'href="{url}">',f'href="{url}" aria-current="page">')
    action=f'<a class="status" href="{status}" aria-label="Network status">{pulse}<span class="desktop-word">Network </span>status</a>' if name!='status' else f'<a class="status" href="{site}">Home</a>'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{desc}"><meta name="theme-color" content="#050a14">
<link rel="canonical" href="{url}">
<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48 64x64">
<link rel="icon" type="image/png" sizes="32x32" href="/icon-32-v1.png">
<link rel="icon" type="image/svg+xml" sizes="any" href="/favicon-v1.svg">
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<link rel="stylesheet" href="/network-v3.css">{extra}<link rel="stylesheet" href="/share-v1.css"><link rel="stylesheet" href="/{UI_CSS}">
<script defer src="/share-v1.js" integrity="{share_pin}"></script>
<script defer src="/{UI_SCRIPT}" integrity="{UI_SCRIPT_PIN}"></script>
{social_metadata(name, url, title, desc)}
</head><body id="top"><a class="skip" href="#content">Skip to content</a><header><div class="wrap">{brand}{navigation}<div class="header-actions">{share_button}{action}</div></div></header>
{share_sheet(name, url, title)}
<main id="content" tabindex="-1">{body}</main><footer class="wrap site-footer">{brand}<span>MEGB · Local regtest preview</span><div class="footer-links"><a href="{site}testing">Start testing</a><a href="{site}developers">Developers</a><a href="{site}roadmap">Roadmap</a><a href="{status}">Network status</a><a href="#top">Back to top ↑</a></div></footer></body></html>'''


def roadmap(body):
    return html_page('roadmap','MeglaBit | Launch roadmap and project tracker','Track MeglaBit development from private testing to mainnet. Filter verified milestones, work in progress, pending decisions and deferred steps.',body)
