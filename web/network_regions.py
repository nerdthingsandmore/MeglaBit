"""Public staging locations shared by both maps."""
from html import escape
from pathlib import Path


# Add a public region here using approximate coordinates. The basemap spans
# 180° W to 180° E and 84° N to 58° S. Never add host names or addresses.
REGIONS = (
    ("new-jersey", "New Jersey", "North America", "Coordination hub", -74.5, 40.1),
    ("europe", "Europe", "Europe", "Regional validator", 10.0, 51.0),
    ("singapore", "Singapore", "Asia-Pacific", "Regional validator", 103.8, 1.35),
)


def write_network_css():
    positions = []
    for key, _, _, _, longitude, latitude in REGIONS:
        x = (longitude + 180) / 360 * 100
        y = (84 - latitude) / 142 * 100
        positions.append(
            f'.region-pin[data-region="{key}"] {{ left: {x:.4f}%; top: {y:.4f}%; }}'
        )
    stylesheet = Path("network-map.css").read_text()
    Path("network-map-v1.css").write_text(stylesheet + "\n".join(positions) + "\n")


def network_section(status, arrow, *, full_page=False):
    pins, cards = [], []
    region_heading = 'h2' if full_page else 'h3'
    for key, label, area, role, _, _ in REGIONS:
        region = escape(label)
        pins.append(
            f'<a class="region-pin" data-region="{key}" href="#region-{key}">'
            f'<span>{region}</span></a>'
        )
        cards.append(
            f'<li id="region-{key}" tabindex="-1"><{region_heading}>{region}</{region_heading}>'
            f'<p>{escape(role)}{f" · {escape(area)}" if area != label else ""}</p></li>'
        )
    heading = "h1" if full_page else "h2"
    style = "regional-network regional-network-full" if full_page else "regional-network"
    link = f'<a class="text" href="{status}#regional">See network tests {arrow}</a>'
    if not full_page:
        link = f'<a class="text" href="/network">Open full map {arrow}</a>'
    return f'''<section class="{style}" id="network" aria-labelledby="regional-network-title">
<div class="regional-heading">
  <div><{heading} id="regional-network-title">Regional network</{heading}>
  <p>MeglaBit nodes verify and relay test blocks across {len(REGIONS)} regions.</p></div>
  {link}
</div>
<div class="regional-panel">
  <div class="regional-map" role="group" aria-label="Map of staging nodes">
    <div class="regional-map-plane">
      <!-- Basemap made with Natural Earth public-domain land polygons. -->
      <img src="/network-map-v1.webp" alt="" width="1800" height="710" decoding="async">
      {''.join(pins)}
    </div>
  </div>
  <div class="regional-directory">
    <div class="regional-mode">Private staging</div>
    <ul aria-label="Staging nodes">{''.join(cards)}</ul>
  </div>
</div></section>'''
