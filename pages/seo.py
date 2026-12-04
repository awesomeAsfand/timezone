"""Head tags for every page: title, description, canonical, robots, Open Graph and
structured data (BreadcrumbList everywhere, WebPage with dateModified, FAQPage only where
the same questions are on the page, Organization on the home page)."""

from dataclasses import dataclass, field
from datetime import date

from django.conf import settings
from django.templatetags.static import static


def absolute(path: str) -> str:
    return f"https://{settings.SITE_DOMAIN}{path}"


@dataclass
class Seo:
    title: str
    description: str
    path: str
    indexable: bool = True
    image: str = "page"  # static/og/<image>.png, one per page type
    updated: date | None = None
    breadcrumbs: list[tuple[str, str]] = field(default_factory=list)  # (name, path)
    qa: list = field(default_factory=list)  # facts.QA
    organization: bool = False

    @property
    def full_title(self) -> str:
        return f"{self.title} – {settings.SITE_NAME}"

    @property
    def canonical(self) -> str:
        return absolute(self.path)

    @property
    def image_url(self) -> str:
        url = static(f"og/{self.image}.png")
        return url if url.startswith("http") else absolute(url)

    @property
    def robots(self) -> str:
        return "index, follow" if self.indexable else "noindex, follow"

    @property
    def json_ld(self) -> list[dict]:
        site = {"@type": "WebSite", "name": settings.SITE_NAME, "url": absolute("/")}
        crumbs = [("Home", "/"), *self.breadcrumbs]
        data = [
            {
                "@context": "https://schema.org",
                "@type": "WebPage",
                "name": self.title,
                "description": self.description,
                "url": self.canonical,
                "isPartOf": site,
                "inLanguage": "en",
                **({"dateModified": self.updated.isoformat()} if self.updated else {}),
            },
            {
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": i, "name": name, "item": absolute(path)}
                    for i, (name, path) in enumerate(crumbs, start=1)
                ],
            },
        ]
        if self.qa:
            data.append(
                {
                    "@context": "https://schema.org",
                    "@type": "FAQPage",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": q.question,
                            "acceptedAnswer": {"@type": "Answer", "text": q.answer},
                        }
                        for q in self.qa
                    ],
                }
            )
        if self.organization:
            data.append(
                {
                    "@context": "https://schema.org",
                    "@type": "Organization",
                    "name": settings.SITE_NAME,
                    "url": absolute("/"),
                    **({"email": settings.CONTACT_EMAIL} if settings.CONTACT_EMAIL else {}),
                }
            )
        return data
