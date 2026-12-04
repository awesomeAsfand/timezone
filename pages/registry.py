"""Static pages the site has built: key -> (path, title used in links).

A key listed in data/wave1.csv but not here gets a Page row and can be published, but goes
live only when it is added here.
"""

STATIC_PAGES = {
    "home": ("/", "World clock and meeting planner"),
    "planner": ("/meeting-planner/", "Meeting planner"),
    "how-it-works": ("/how-it-works/", "How it works"),
    "about": ("/about/", "About"),
    "contact": ("/contact/", "Contact"),
    "privacy": ("/privacy/", "Privacy"),
    "terms": ("/terms/", "Terms of use"),
    "widget": ("/widget/", "World clock widget"),
}
