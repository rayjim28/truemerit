"""Single source of truth for public information pages and publication rules."""
from dataclasses import dataclass


@dataclass(frozen=True)
class InformationPage:
    title: str
    settings_key: str
    description: str
    requires_content: bool = False

    def body(self, settings):
        return (settings.get(self.settings_key) or '') if self.settings_key else ''

    def published(self, settings):
        return not self.requires_content or bool(self.body(settings).strip())


PAGES = {
    'shipping': InformationPage('Shipping information', 'shipping_policy',
        'Review TrueMerit Cleaning Supplies delivery options, shipping charges and shipping policy.'),
    'returns': InformationPage('Returns & refunds', 'return_policy',
        'Read TrueMerit Cleaning Supplies return and refund policy and find order support.'),
    'contact': InformationPage('Contact TrueMerit Cleaning Supplies', '',
        'Contact TrueMerit Cleaning Supplies for customer support, order questions or bulk pricing.'),
    'privacy': InformationPage('Privacy policy', 'privacy_policy',
        'Read the published TrueMerit Cleaning Supplies privacy policy.', True),
    'terms': InformationPage('Terms of service', 'terms_of_service',
        'Read the published TrueMerit Cleaning Supplies terms of service.', True),
}


def information_paths(settings):
    return ['/information/' + topic for topic, page in PAGES.items()
            if page.published(settings)]
